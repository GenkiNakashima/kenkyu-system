import json
import re
import os
import ast

def load_question_patterns(filename='json/question_patterns.json'):
    """
    問題テンプレートをJSONファイルから読み込む
    """
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            patterns = json.load(f)['patterns']
        print(f"Loaded {len(patterns)} question patterns")
        return patterns
    except Exception as e:
        print(f"Error loading question patterns: {str(e)}")
        # デフォルトパターンを返す
        return [
            {
                "structure": "outside_control",
                "question_template": "行番号 {line} の{comment}時点での {vars} の値は何ですか？"
            },
            {
                "structure": "loops",
                "question_template": "行番号 {line} の{comment}時点で{iteration}回目の繰り返し時の {vars} の値は何ですか？"
            }
        ]

def format_number(value):
    """数値の表示形式を統一する"""
    try:
        # 数値かどうかチェック
        if isinstance(value, (int, float)):
            return value  # 数値の場合はそのまま返す
        
        # 文字列の場合
        value_str = str(value).strip()
        
        # 16進数の場合（0xで始まる）
        if value_str.startswith('0x'):
            try:
                return int(value_str, 16)
            except:
                return value_str
        
        # 配列の要素の場合
        if value_str.startswith('{') and value_str.endswith('}'):
            # 配列の要素を数値に変換
            elements = value_str.strip('{}').split(',')
            return [format_number(elem.strip()) for elem in elements]
        
        # 通常の数値変換を試みる
        try:
            if '.' in value_str:
                return float(value_str)
            else:
                return int(value_str)
        except:
            return value_str
    except:
        return value

def detect_string_variables(code):
    """コードから文字列変数を検出"""
    # char配列の定義を検出
    char_array_pattern = r'char\s+(\w+)\s*\[\s*\]'
    string_vars = re.findall(char_array_pattern, code)
    
    # DIA_CHAR_ARRAYマクロの使用から変数を検出
    macro_pattern = r'DIA_CHAR_ARRAY\s*\((\w+)'
    string_vars.extend(re.findall(macro_pattern, code))
    
    return list(set(string_vars))  # 重複を除去

def is_string_program(code):
    """文字列処理プログラムかどうかを判定"""
    # 文字列処理プログラムの特徴を示すパターン
    string_patterns = [
        r'char.*\[\].*=',  # 文字列初期化 ([]を正規表現でエスケープ)
        'DIA_CHAR_ARRAY',  # 文字配列表示マクロ
        r'\[\w+\].*=.*',   # 文字列要素の操作
    ]
    
    # 配列の特徴を持つが、必ずしも文字列処理プログラムとは限らない場合
    array_patterns = [
        r'int\s+\w+\s*\[\s*\]',  # int配列
        r'double\s+\w+\s*\[\s*\]',  # double配列
        r'float\s+\w+\s*\[\s*\]',  # float配列
    ]
    
    # まず文字列処理が含まれるかチェック
    has_string_features = any(re.search(pattern, code) for pattern in string_patterns)
    
    # 一般的な配列処理が含まれるかチェック
    has_array_features = any(re.search(pattern, code) for pattern in array_patterns)
    
    # 文字列パターンがあり、配列パターンがないか、文字列処理が明示的に行われている場合は文字列処理と判断
    return has_string_features and (not has_array_features or 'char' in code)

def format_string_array_answer(array_str, array_var, counter_var, execution_data):
    """文字列配列の答えを整形"""
    # 配列データを解析 ({'l', 'i', 's', 'a', '\u0000'} 形式)
    content = array_str.strip("{}")
    chars = [c.strip("'") for c in content.split(", ")]
    
    # 解答を整形
    formatted_answers = []
    for i, char in enumerate(chars):
        if char in ['\\0', '\\x00', '\u0000']:
            char_str = '\\0'
        else:
            char_str = char
        formatted_answers.append(f"{counter_var}={i}, {array_var}[{counter_var}]={char_str}")
    
    return "\n".join(formatted_answers)

def detect_loop_in_code(code, line_num):
    """コード内のループを検出し、指定行がループ内かどうかを判定"""
    print(f"\n=== Detecting Loop for line {line_num} ===")
    lines = code.splitlines()
    
    # ループ開始位置と対応する終了位置を検出
    loop_ranges = []
    open_brackets = []
    bracket_levels = []  # 括弧のレベルを追跡
    
    # ループパターン
    loop_patterns = [
        r'^\s*for\s*\(', 
        r'^\s*while\s*\(',
        r'^\s*do\s*{'
    ]
    
    print("Analyzing code lines:")
    for i, line in enumerate(lines, 1):
        print(f"Line {i}: {line.strip()}")
        
        # 開始括弧をカウント
        open_count = line.count('{')
        # 終了括弧をカウント
        close_count = line.count('}')
        
        # ループ開始位置を検出
        if any(re.search(pattern, line) for pattern in loop_patterns):
            print(f"Found loop at line {i}")
            if '{' in line:
                open_brackets.append((i, 'loop', len(bracket_levels)))
                print(f"Added loop start at line {i}")
            else:
                # 次の行で開始括弧を探す
                for j in range(i, min(i+5, len(lines)+1)):
                    if j < len(lines)+1 and '{' in lines[j-1]:
                        open_brackets.append((i, 'loop', len(bracket_levels)))
                        print(f"Added loop start at line {i} (bracket at line {j})")
                        break
        
        # その他のブロック開始位置（ループでない）
        for _ in range(open_count):
            bracket_levels.append((i, 'block' if not open_brackets or open_brackets[-1][0] != i else open_brackets[-1][1]))
            
        # ブロック終了位置
        for _ in range(close_count):
            if bracket_levels:
                start_line, block_type = bracket_levels.pop()
                # ループのブロック終了を記録
                if block_type == 'loop' and open_brackets and open_brackets[-1][2] == len(bracket_levels):
                    start_pos, _, _ = open_brackets.pop()
                    loop_ranges.append((start_pos, i))
                    print(f"Added loop range: {start_pos}-{i}")
    
    print(f"Found loop ranges: {loop_ranges}")
    
    # 指定行がループ範囲内かチェック
    for start, end in loop_ranges:
        if start <= line_num <= end:
            print(f"Line {line_num} is in loop range {start}-{end}")
            return True, start, end
    
    print(f"Line {line_num} is not in any loop")
    return False, None, None

def estimate_loop_iterations(code, line_num):
    """コードからループの繰り返し回数を推定"""
    lines = code.splitlines()
    
    # 該当する行がループ内かチェック
    is_in_loop, loop_start, _ = detect_loop_in_code(code, line_num)
    
    if not is_in_loop or not loop_start:
        return 0
    
    # ループの行を取得
    loop_line = lines[loop_start-1].strip()
    
    # for ループの場合
    for_match = re.search(r'for\s*\(\s*(int\s+)?(\w+)\s*=\s*(\d+)\s*;\s*\2\s*[<>]=?\s*([^;]+)\s*;', loop_line)
    if for_match:
        var_name = for_match.group(2)  # ループ変数
        start_val = int(for_match.group(3))  # 開始値
        end_expr = for_match.group(4).strip()  # 終了条件
        
        # 終了値が定数の場合
        if end_expr.isdigit():
            end_val = int(end_expr)
            # ループの方向を判断
            if '<' in loop_line:
                return end_val - start_val
            elif '>' in loop_line:
                return start_val - end_val
        
        # 変数の場合は固定値を仮定
        else:
            # 例えば変数名が n なら、よくある値として3を返す
            if end_expr == 'n':
                return 3
            return 3  # デフォルトの回数
    
    # while ループの場合
    while_match = re.search(r'while\s*\(\s*(\w+)\s*[<>]=?\s*(\d+)', loop_line)
    if while_match:
        return 3  # 一般的なwhile文は3回と仮定
    
    # do-while ループの場合
    if re.search(r'do\s*{', loop_line):
        return 3  # 一般的なdo-while文は3回と仮定
    
    # デフォルトとして3回を返す
    return 3

def detect_variables(code, execution_data):
    """プログラムから変数を検出する"""
    # char配列の変数を検出
    char_array_pattern = r'char\s+(\w+)\s*\[\s*\]'
    array_vars = re.findall(char_array_pattern, code)
    
    # カウンタ変数を検出（for文とwhile文の両方に対応）
    counter_patterns = [
        r'for\s*\(\s*(?:int\s+)?(\w+)\s*=',  # for (int i = 0; ...) or for (i = 0; ...)
        r'for\s*\(\s*(\w+)\s*=',             # for(i=0; ...)
        r'int\s+(\w+)\s*=\s*0\s*;[^;]*while', # int i = 0; ... while
        r'(\w+)\s*=\s*0\s*;[^;]*while'        # i = 0; ... while
    ]
    
    counter_vars = []
    for pattern in counter_patterns:
        matches = re.findall(pattern, code)
        counter_vars.extend(matches)
    
    # execution_dataからも変数名を検出
    for line_data in execution_data.values():
        for var_data in line_data:
            var_name = var_data['variable']
            if '[i]' in var_name:
                array_var = var_name.split('[')[0]
                if array_var not in array_vars:
                    array_vars.append(array_var)
            elif '[]' in var_name:
                array_var = var_name.split('[]')[0]
                if array_var not in array_vars:
                    array_vars.append(array_var)
    
    # 重複を削除
    array_vars = list(dict.fromkeys(array_vars))
    counter_vars = list(dict.fromkeys(counter_vars))
    
    # デフォルト値を設定
    if not array_vars:
        array_vars = ['s']
    if not counter_vars:
        counter_vars = ['i']
    
    return array_vars[0], counter_vars[0]  # 最初に見つかった変数名を使用

def format_string_array_answer(array_str, array_var, counter_var, execution_data):
    """文字列配列の答えを整形"""
    # 配列データを解析 ({'l', 'i', 's', 'a', '\u0000'} 形式)
    content = array_str.strip("{}")
    chars = [c.strip("'") for c in content.split(", ")]
    
    # 解答を整形
    formatted_answers = []
    for i, char in enumerate(chars):
        if char in ['\\0', '\\x00', '\u0000']:
            char_str = '\\0'
        else:
            char_str = char
        formatted_answers.append(f"{counter_var}={i}, {array_var}[{counter_var}]={char_str}")
    
    return "\n".join(formatted_answers)

def generate_string_questions(execution_data, question_patterns, comment_mapping, macro_locations, line_mapping, code):
    """文字列プログラム用の問題生成"""
    questions = []
    
    # プログラムから実際の変数名を検出
    array_var, counter_var = detect_variables(code, execution_data)
    print(f"Detected variables - array: {array_var}, counter: {counter_var}")
    
    # 1. 文字列全体の状態を問う問題
    for line, vars_data in sorted(execution_data.items(), key=lambda x: int(x[0])):
        for var_data in vars_data:
            if var_data['variable'].endswith('[]'):
                current_array_var = var_data['variable'][:-2]
                comment_letter = comment_mapping.get(int(line), '')
                question = next((p for p in question_patterns if p['structure'] == 'string_array_content'), None)
                
                if not question:
                    continue
                
                # 配列データを直接使用
                answer = format_string_array_answer(
                    var_data['value'], 
                    current_array_var, 
                    counter_var,
                    execution_data
                )
                
                # 変数情報の整理
                var_names = []
                for line in answer.split('\n'):
                    parts = line.split(',')
                    for part in parts:
                        var_name = part.split('=')[0].strip()
                        if var_name not in var_names:
                            var_names.append(var_name)
                
                questions.append((
                    question['question_template'].format(
                        line=line,
                        comment=f"({comment_letter})" if comment_letter else "",
                        vars=current_array_var
                    ),
                    answer,
                    var_names,
                    {'array_var': current_array_var, 'counter_var': counter_var}
                ))

    # 2. 文字列の繰り返し処理問題
    string_lines = sorted(execution_data.keys(), key=int)
    comparison_lines = [line for line in string_lines 
                       if any('[i]' in v['variable'] for v in execution_data[line])][:2]  # 最初の2行のみ使用
    
    if len(comparison_lines) >= 2:
        first_line, second_line = comparison_lines
        var_name = next((v['variable'] for v in execution_data[first_line] if '[i]' in v['variable']), None)
        
        if var_name:
            # イテレーションごとのデータを抽出
            iterations = []
            
            # 各行のすべての変数データを取得
            first_line_data = execution_data[first_line]
            second_line_data = execution_data[second_line]
            
            # 変数名からベース名を抽出（例: a[i] -> a）
            base_var_name = var_name.split('[')[0]
            
            # すべてのインデックスを収集
            all_indices = set()
            for var_data in first_line_data + second_line_data:
                if '[i]' in var_data['variable'] or f'[{counter_var}]' in var_data['variable']:
                    match = re.search(r'\[\s*(\d+)\s*\]', str(var_data))
                    if match:
                        all_indices.add(int(match.group(1)))
            
            # インデックスごとの各行でのデータを統合
            for idx in sorted(all_indices):
                iteration_data = []
                
                # 最初の行のデータを取得
                first_line_values = []
                for var_data in first_line_data:
                    if (f'[{idx}]' in var_data['variable'] or 
                        (counter_var in var_data['variable'] and var_data['value'] == idx)):
                        first_line_values.append(var_data)
                
                # 2番目の行のデータを取得
                second_line_values = []
                for var_data in second_line_data:
                    if (f'[{idx}]' in var_data['variable'] or 
                        (counter_var in var_data['variable'] and var_data['value'] == idx)):
                        second_line_values.append(var_data)
                
                if first_line_values and second_line_values:
                    # 両方の行のデータを統合
                    for first_var in first_line_values:
                        var_type = 'array_element' if '[' in first_var['variable'] else 'counter_variable'
                        iteration_data.append({
                            'line': first_line,
                            'variable': first_var['variable'],
                            'value': first_var['value'],
                            'type': var_type
                        })
                    
                    for second_var in second_line_values:
                        var_type = 'array_element' if '[' in second_var['variable'] else 'counter_variable'
                        iteration_data.append({
                            'line': second_line,
                            'variable': second_var['variable'],
                            'value': second_var['value'],
                            'type': var_type
                        })
                    
                    if iteration_data:
                        iterations.append(iteration_data)
            
            if iterations:
                comment1 = comment_mapping.get(int(first_line), '')
                comment2 = comment_mapping.get(int(second_line), '')
                
                question_template = next((p for p in question_patterns if p['structure'] == 'string_char_comparison'), None)
                
                if question_template:
                    # 最初のイテレーションのデータを使用して問題を作成
                    first_iteration = iterations[0]
                    var_values = []
                    var_names = []
                    
                    # 両方の行のデータを含む
                    for var_data in first_iteration:
                        var_names.append(var_data['variable'])
                        var_values.append(str(var_data['value']))
                    
                    loop_info = {
                        'is_loop': True,
                        'line1': first_line,
                        'line2': second_line,
                        'current_iteration': 1,
                        'total_iterations': len(iterations),
                        'all_iterations': iterations,
                        'count_as_separate_problems': True
                    }
                    
                    # ループ終了後の行番号を特定
                    loop_end_line = second_line
                    after_loop_line = str(loop_end_line + 1)  # ループ終了直後の行番号（str型で）

                    after_loop_vars = []
                    if after_loop_line in execution_data:
                        for var_data in execution_data[after_loop_line]:
                            # 配列全体の変数（例: 'values'）を抽出
                            if var_data['type'] == 'array_variable' or (
                                isinstance(var_data['value'], str) and var_data['value'].startswith("{") and var_data['value'].endswith("}")
                            ):
                                # 文字列→リストに変換
                                array_list = parse_array_value(var_data['value'])
                                after_loop_vars.append({
                                    'variable': var_data['variable'],
                                    'value': array_list
                                })
                            else:
                                after_loop_vars.append({
                                    'variable': var_data['variable'],
                                    'value': var_data['value']
                                })
                    loop_info['after_loop'] = after_loop_vars
                    
                    question = question_template['question_template'].format(
                        iteration=1,
                        line1=first_line,
                        line2=second_line,
                        comment1=f"({comment1})" if comment1 else "",
                        comment2=f"({comment2})" if comment2 else "",
                        var1=var_name,
                        var2=var_name
                    )
                    
                    # すべての値をコンマ区切りでつなげる
                    answer_str = ', '.join(var_values)
                    
                    questions.append((question, answer_str, var_names, loop_info))
    
    return questions

def analyze_loop_iterations(execution_data, line):
    """ループの実際の繰り返しをデータから解析"""
    print(f"\n=== Analyzing Loop Iterations for line {line} ===")
    iterations = []
    
    # この行のデータを取得
    vars_in_line = execution_data.get(str(line), [])  # 文字列キーで検索
    if not vars_in_line:
        vars_in_line = execution_data.get(line, [])  # 数値キーで検索
    
    print(f"Variables data found for line {line}: {len(vars_in_line)} entries")
    print(f"Variables data: {vars_in_line}")
    
    if not vars_in_line:
        print("No data found for this line")
        return iterations, 0
    
    # 変数ごとにデータをグループ化
    var_groups = {}
    for var_data in vars_in_line:
        var_name = var_data['variable']
        if var_name not in var_groups:
            var_groups[var_name] = []
        var_groups[var_name].append(var_data)
    
    print(f"Variable groups: {var_groups}")
    
    # 各変数の出現回数を確認
    var_occurrences = {name: len(data) for name, data in var_groups.items()}
    print(f"Variable occurrences: {var_occurrences}")
    
    # 最も出現回数が多い変数をループカウンタとして使用
    max_occurrences = max(var_occurrences.values())
    loop_iterations = max_occurrences
    print(f"Detected {loop_iterations} iterations")
    
    # 各イテレーションのデータを構築
    for i in range(loop_iterations):
        iteration_data = []
        for var_name, var_list in var_groups.items():
            if i < len(var_list):
                iteration_data.append(var_list[i])
            elif var_list:
                # データが足りない場合は最後の値を使用
                iteration_data.append(var_list[-1])
        
        if iteration_data:
            iterations.append(iteration_data)
            print(f"Iteration {i+1} data: {iteration_data}")
    
    print(f"Final iterations found: {len(iterations)}")
    return iterations, len(iterations)

def generate_questions(execution_data, question_patterns, comment_mapping, macro_locations, line_mapping, code):
    """実行データから問題を生成する関数"""
    questions = []
    
    print("\n=== Generate Questions - Debug Information ===")
    print(f"Execution data: {execution_data}")
    print(f"Macro locations: {macro_locations}")
    print(f"Comment mapping: {comment_mapping}")
    print(f"Code:\n{code}")
    
    # 文字列処理プログラムの場合、専用の処理を使用
    if is_string_program(code):
        print("Detected string processing program, using string-specific question generation")
        string_questions = generate_string_questions(execution_data, question_patterns, comment_mapping, 
                                      macro_locations, line_mapping, code)
        if string_questions:
            return string_questions
        else:
            print("No string questions generated, falling back to standard question generation")
    else:
        print("Not a string processing program, using standard question generation")
    
    # 行番号のマッピングを反転
    reverse_line_mapping = {v: k for k, v in line_mapping.items()}
    print(f"Line mapping: {line_mapping}")
    print(f"Reverse line mapping: {reverse_line_mapping}")
    
    # ループコードを検出
    loop_pattern = r'(?:for|while)\s*\(.*\)\s*\{'  # whileループも検出
    loop_lines = []
    code_lines = code.splitlines()
    for i, line in enumerate(code_lines, 1):
        if re.search(loop_pattern, line):
            loop_lines.append(i)
            print(f"Detected loop at line {i}: {line.strip()}")
    
    # ループの範囲を検出
    loop_ranges = []
    for loop_line in loop_lines:
        is_in_loop, start, end = detect_loop_in_code(code, loop_line)
        if is_in_loop and start and end:
            loop_ranges.append((start, end))
            print(f"Loop range: lines {start}-{end}")
    
    print(f"All loop ranges: {loop_ranges}")
    
    # 各行のデータについて処理
    for formatted_line, vars_data in sorted(execution_data.items(), key=lambda x: int(x[0])):
        print(f"\nProcessing line {formatted_line}")
        original_line = reverse_line_mapping.get(int(formatted_line))
        
        if original_line:
            str_original_line = str(original_line)
            comment_letter = comment_mapping.get(int(formatted_line), '')
            comment_part = f"({comment_letter})" if comment_letter else ""
            
            # 行がループ内にあるかチェック
            is_in_loop = False
            loop_start = None
            loop_end = None
            for start, end in loop_ranges:
                if start <= original_line <= end:
                    is_in_loop = True
                    loop_start = start
                    loop_end = end
                    print(f"Line {formatted_line} is in loop range {start}-{end}")
                    break
            
            if is_in_loop:
                # ループ内の問題として処理
                print(f"Processing as loop context for line {formatted_line}")
                
                # ループの繰り返し回数を解析
                iterations, total_iterations = analyze_loop_iterations(execution_data, formatted_line)
                
                if iterations and iterations[0]:
                    loop_template = next((t for t in question_patterns if t['structure'] == 'loops'), None)
                    if not loop_template:
                        print("Warning: No loop question template found")
                        continue
                    
                    # 最初の繰り返しの変数を取得
                    first_iteration = iterations[0]
                    var_names = [v['variable'] for v in first_iteration]
                    var_values = []
                    answers_by_var = {}
                    for v in first_iteration:
                        if v['type'] == 'array_variable':
                            arr = parse_array_value(v['value'])
                            var_values.append(", ".join(map(str, arr)))
                            answers_by_var[v['variable']] = arr
                        else:
                            var_values.append(str(v['value']))
                            answers_by_var[v['variable']] = v['value']
                    
                    print(f"First iteration variables: {var_names}")
                    print(f"First iteration values: {var_values}")
                    
                    # ループ情報を構築
                    loop_info = {
                        'is_loop': True,
                        'current_iteration': 1,
                        'total_iterations': total_iterations,
                        'line': formatted_line,
                        'loop_start': loop_start,
                        'loop_end': loop_end,
                        'all_iterations': iterations,
                        'count_as_separate_problems': True,
                        'answers_by_var': answers_by_var
                    }
                    
                    # ループ終了後の行番号を特定
                    loop_end_line = loop_end
                    after_loop_line = str(loop_end_line + 1)  # ループ終了直後の行番号（str型で）

                    after_loop_vars = []
                    if after_loop_line in execution_data:
                        for var_data in execution_data[after_loop_line]:
                            # 配列全体の変数（例: 'values'）を抽出
                            if var_data['type'] == 'array_variable' or (
                                isinstance(var_data['value'], str) and var_data['value'].startswith("{") and var_data['value'].endswith("}")
                            ):
                                # 文字列→リストに変換
                                array_list = parse_array_value(var_data['value'])
                                after_loop_vars.append({
                                    'variable': var_data['variable'],
                                    'value': array_list
                                })
                            else:
                                after_loop_vars.append({
                                    'variable': var_data['variable'],
                                    'value': var_data['value']
                                })
                    loop_info['after_loop'] = after_loop_vars
                    
                    # 問題文を生成
                    question = loop_template['question_template'].format(
                        line=formatted_line,
                        iteration=1,
                        vars=', '.join(var_names),
                        comment=comment_part
                    )
                    
                    print(f"Generated question: {question}")
                    print(f"Answer values: {var_values}")
                    
                    questions.append((question, ', '.join(var_values), var_names, loop_info))
            
            else:
                print(f"Processing as outside control for line {formatted_line}")
                
                # 変数と値を収集
                normal_vars = [v for v in vars_data if v['type'] in ['normal_variable', 'array_element', 'array_variable']]
                if normal_vars:
                    var_names = []
                    var_values = []
                    answers_by_var = {}
                    
                    for var_data in normal_vars:
                        value = var_data['value']
                        var_name = var_data['variable']
                        
                        # 配列変数の場合
                        if var_data['type'] == 'array_variable':
                            array_list = parse_array_value(value)
                            var_names.append(var_name)
                            var_values.append(", ".join(map(str, array_list)))
                            answers_by_var[var_name] = array_list
                        else:
                            # 通常の変数の場合
                            if isinstance(value, (int, float)):
                                var_values.append(str(value))
                                answers_by_var[var_name] = value
                            else:
                                formatted_value = format_number(value)
                                var_values.append(str(formatted_value))
                                answers_by_var[var_name] = formatted_value
                            var_names.append(var_name)
                    
                    # 問題文を生成
                    outside_template = next((t for t in question_patterns if t['structure'] == 'outside_control'), None)
                    if not outside_template:
                        print("Warning: No outside_control question template found")
                        continue
                    
                    question = outside_template['question_template'].format(
                        line=formatted_line,
                        vars=', '.join(var_names),
                        comment=comment_part
                    )
                    
                    questions.append((question, ', '.join(var_values), var_names, {'answers_by_var': answers_by_var}))
    
    print(f"Generated {len(questions)} questions in total")
    return questions

def save_generated_questions(questions, filename='json/generated_questions.json'):
    """生成した問題をJSONファイルに保存"""
    # ディレクトリが存在しない場合は作成
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(questions, f, ensure_ascii=False, indent=2)
    print(f"Questions have been saved to {filename}")

def save_questions_to_db(questions, code_sample_id):
    """問題をデータベースに保存する"""
    from models import db, Question  # app.py環境に合わせてインポート

    for i, question_data in enumerate(questions):
        question_text, correct_answer, variables, loop_info = (
            question_data[0],
            question_data[1],
            question_data[2] if len(question_data) > 2 else [],
            question_data[3] if len(question_data) > 3 else None
        )
        
        # 問題タイプを判断
        question_type = 'value'  # デフォルト
        if loop_info and loop_info.get('is_loop'):
            question_type = 'loop'
        elif '文字列' in question_text:
            question_type = 'string'
        elif '配列' in question_text:
            question_type = 'array'
        elif '指す先' in question_text:
            question_type = 'pointer'
                
        # 行番号を抽出
        line_number = None
        if '行番号' in question_text:
            try:
                line_number = int(question_text.split('行番号')[1].split()[0])
            except:
                pass
                    
        # コメントマーカーを抽出
        comment_marker = None
        if '(' in question_text and ')' in question_text:
            try:
                comment_marker = question_text.split('(')[1].split(')')[0]
            except:
                pass
        
        # データベースに保存
        question = Question(
            code_sample_id=code_sample_id,
            question_text=question_text,
            correct_answer=correct_answer,
            question_type=question_type,
            line_number=line_number,
            comment_marker=comment_marker,
            variables=json.dumps(variables),
            loop_info=json.dumps(loop_info) if loop_info else None
        )
            
        db.session.add(question)
    
    db.session.commit()
    print(f"Saved {len(questions)} questions to database for code sample ID {code_sample_id}")

def parse_array_value(value):
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        result = []
        for v in value[1:-1].split(","):
            v = v.strip().strip("'").strip('"')
            # 数値ならintに、そうでなければそのまま
            try:
                result.append(int(v))
            except ValueError:
                result.append(v)
        return result
    return value

def parse_user_array_answer(user_answer):
    # 例: "[l, i, s, a, \\x00]" や "l, i, s, a, \\x00" をリストに
    try:
        # まずリストとしてパース
        if user_answer.startswith("[") and user_answer.endswith("]"):
            return ast.literal_eval(user_answer)
        # カンマ区切り文字列
        return [x.strip().strip("'").strip('"') for x in user_answer.split(",")]
    except Exception:
        return [user_answer]

if __name__ == "__main__":
    print("This script is not meant to be run directly.")
    print("Import and use its functions in app.py or other scripts.")














