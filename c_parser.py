from pycparser import c_parser, c_ast

def determine_macro_locations(code):
    """
    コード内のマクロの位置を特定する拡張版
    制御構造（ループ、条件分岐）との関係を判定
    """
    # 既存のパーサーを試す
    try:
        from c_parser import determine_macro_locations as original_determine_macro_locations
        result = original_determine_macro_locations(code)
        if result:
            print(f"C parser: マクロ位置を {len(result)} 箇所検出")
            return result
    except Exception as e:
        print(f"C parserでのエラー: {str(e)}")
    
    # フォールバック処理: 単純な行ベースの解析
    print("フォールバック: 簡易マクロ検出を実行")
    lines = code.splitlines()
    macro_locations = {}
    control_stack = []  # 制御構造のスタック
    in_function = False
    
    # コメントマーカーを検出
    comment_markers = []
    for i, line in enumerate(lines, 1):
        if '/*(' in line and ')' in line:
            try:
                marker = line.split('(')[1].split(')')[0]
                comment_markers.append((i, marker))
                print(f"行 {i} にコメントマーカー ({marker}) を検出")
            except:
                pass
    
    for i, line in enumerate(lines, 1):
        stripped_line = line.strip()
        
        # 関数の開始を検出
        if 'int main' in line or 'void main' in line:
            in_function = True
            continue
        
        # 制御構造の開始を検出
        if '{' in line:
            control_type = ''
            if 'for' in line or 'while' in line:
                control_type = 'loop'
            elif 'if' in line:
                control_type = 'if'
            elif 'else if' in line:
                control_type = 'else_if'
            elif 'else' in line:
                control_type = 'else'
            
            if control_type:
                control_stack.append((control_type, len(control_stack) + 1))
        
        # 制御構造の終了を検出
        if '}' in line:
            if control_stack:
                control_stack.pop()
        
        # コメントマーカーを検出して処理
        for marker_line, marker in comment_markers:
            if marker_line == i:
                current_control = determine_control_context(control_stack)
                macro_locations[i] = current_control
                print(f"行 {i} にマクロ ({current_control}) を設定")
    
    return macro_locations

def determine_control_context(control_stack):
    """
    現在の制御構造のコンテキストを判定
    """
    if not control_stack:
        return 'outside_control'
    
    # 最も内側の制御構造を取得
    current_control, depth = control_stack[-1]
    
    if current_control in ['if', 'else_if', 'else']:
        parent_controls = [c[0] for c in control_stack[:-1]]
        if 'loop' in parent_controls:
            return 'inside_control_nested'  # ループ内の条件分岐
        return 'inside_conditional'  # 条件分岐のみ
    
    return 'inside_control'  # ループ内

class MacroVisitor(c_ast.NodeVisitor):
    def __init__(self):
        self.macro_locations = {}
        self.control_stack = []
        self.current_function = None
    
    def visit_FuncDef(self, node):
        self.current_function = node.decl.name
        self.generic_visit(node)
        self.current_function = None
    
    def visit_For(self, node):
        self.control_stack.append(('loop', node))
        self.generic_visit(node)
        self.control_stack.pop()
    
    def visit_While(self, node):
        self.control_stack.append(('loop', node))
        self.generic_visit(node)
        self.control_stack.pop()
    
    def visit_If(self, node):
        self.control_stack.append(('if', node))
        self.visit_children_in_block(node.iftrue)
        self.control_stack.pop()
        
        if node.iffalse:
            self.control_stack.append(('else', node))
            self.visit_children_in_block(node.iffalse)
            self.control_stack.pop()
    
    def visit_children_in_block(self, node):
        """ブロック内の子ノードを訪問"""
        if isinstance(node, c_ast.Compound):
            for child in node.block_items or []:
                self.visit(child)
        else:
            self.visit(node)
    
    def visit_FuncCall(self, node):
        if node.name.name in ['DP', 'DI', 'DS', 'DF', 'DIA']:
            line = node.name.coord.line
            context = self.determine_current_context()
            self.macro_locations[line] = context
    
    def determine_current_context(self):
        """現在のコンテキストを判定"""
        if not self.control_stack:
            return 'outside_control'
        
        control_types = [c[0] for c in self.control_stack]
        
        if 'loop' in control_types:
            if 'if' in control_types or 'else' in control_types:
                return 'inside_control_nested'
            return 'inside_control'
            
        if 'if' in control_types or 'else' in control_types:
            return 'inside_conditional'
            
        return 'outside_control'

def parse_c_code(code):
    """CコードをパースしてASTを生成"""
    parser = c_parser.CParser()
    try:
        ast = parser.parse(code)
        visitor = MacroVisitor()
        visitor.visit(ast)
        return visitor.macro_locations
    except:
        return {}

# テスト用の関数
if __name__ == "__main__":
    test_code = """
    #include <stdio.h>
    
    int main() {
        int x = 5;
        int arr[] = {1, 2, 3, 4, 5};
        DP(x);
        DI(x);
        DIA(arr, 5);
        if (x > 0) {
            int y = 10;
            DI(y);
            for (int i = 0; i < 5; i++) {
                DI(i);
                DP(i);
                DIA(arr, 5);
            }
        }
        return 0;
    }
    """
    print(determine_macro_locations(test_code))

