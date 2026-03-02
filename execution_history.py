#保存版
import re


def parse_c_file(content):
    macros = {}
    for macro in ['DI', 'DF', 'DC', 'DS', 'DE', 'DIA']:
        match = re.search(rf'#define\s+{macro}\s*\((.*?)\)\s*(.*)', content, re.DOTALL)
        if match:
            macros[macro] = match.group(2)

    main_content = re.search(r'int\s+main\s*\([^)]*\)\s*{(.*?)}', content, re.DOTALL | re.MULTILINE)

    if main_content:
        return macros, main_content.group(1)
    else:
        return None, None

def simulate_execution(macros, main_content):
    variables = {'__LINE__': 0, '__builtins__': None}
    output = []
    arrays = {}
    tracked_variables = set()

    print("Simulating execution...")
    lines = main_content.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        variables['__LINE__'] = i + 1
        print(f"Processing line {i+1}: {line}")

        # 配列の初期化を処理
        array_init = re.match(r'(int|char)\s+(\w+)\s*\[(\d+)\]\s*=\s*{(.+)};', line)
        if array_init:
            var_type, var_name, size, values = array_init.groups()
            values = [eval(v.strip(), variables) for v in values.split(',')]
            arrays[var_name] = values
            variables[var_name] = values

        # 変数の初期化と代入を処理
        assignment = re.match(r'(int|double|char)?\s*([\w,\s]+)\s*=\s*(.+);', line)
        if assignment:
            var_type, var_names, expression = assignment.groups()
            var_names = [name.strip() for name in var_names.split(',')]
            try:
                value = eval(expression, {"__builtins__": None}, variables)
                for var_name in var_names:
                    variables[var_name] = value
            except:
                print(f"Failed to evaluate: {expression}")

        # for ループを処理
        for_loop = re.match(r'for\s*\((.*)\)\s*{', line)
        if for_loop:
            loop_params = for_loop.group(1).split(';')
            if len(loop_params) == 3:
                init, condition, increment = [p.strip() for p in loop_params]
                exec(init, variables)
                output.append(f"{variables['__LINE__']}: Loop started")
                while eval(condition, variables):
                    # ループ本体の処理
                    j = i + 1
                    while j < len(lines) and lines[j].strip() != '}':
                        sub_line = lines[j].strip()
                        variables['__LINE__'] = j + 1
                        process_line(sub_line, variables, arrays, output, macros, tracked_variables)
                        j += 1

                    # インクリメント
                    process_increment(increment, variables)

                # ループ終了後の変数状態を出力
                variables['__LINE__'] = j + 1
                output.append(f"{variables['__LINE__']}: Loop ended. Variables state:")
                for var in tracked_variables:
                    if var in variables:
                        output.append(f"  {var} = {variables[var]}")
                i = j
            else:
                print("Invalid for loop structure")
        else:
            process_line(line, variables, arrays, output, macros, tracked_variables)

        print(f"Current variables: {variables}")
        print(f"Current output: {output}")
        i += 1

    return output

def process_increment(increment, variables):
    if '++' in increment:
        var_name = increment.replace('++', '').strip()
        variables[var_name] += 1
    elif '--' in increment:
        var_name = increment.replace('--', '').strip()
        variables[var_name] -= 1
    elif '+=' in increment:
        var_name, value = increment.split('+=')
        variables[var_name.strip()] += eval(value.strip(), variables)
    elif '-=' in increment:
        var_name, value = increment.split('-=')
        variables[var_name.strip()] -= eval(value.strip(), variables)
    else:
        exec(increment, variables)

def process_line(line, variables, arrays, output, macros, tracked_variables):
    # 変数の代入を処理
    assignment = re.match(r'(\w+)\s*=\s*(.+);', line)
    if assignment:
        var_name, expression = assignment.groups()
        try:
            variables[var_name] = eval(expression, variables)
        except:
            print(f"Failed to evaluate: {expression}")

    # if文の処理
    if_statement = re.match(r'if\s*\((.*?)\)\s*{', line)
    if if_statement:
        condition = if_statement.group(1)
        if eval(condition, variables):
            return True

    # マクロの処理
    for macro, pattern in macros.items():
        macro_call = re.search(rf'{macro}\((.*?)\);', line)
        if macro_call:
            # 引数をカンマで分割
            args = [arg.strip() for arg in macro_call.group(1).split(',')]
            
            if macro == 'DIA':
                var_name, size = args
                tracked_variables.add(var_name)
                size = int(eval(size, variables))
                array_values = arrays.get(var_name, [])[:size]
                output.append(f"{variables['__LINE__']}: {var_name}[] = {{{', '.join(map(str, array_values))}}}")
            elif macro == 'DE':
                expression = args[0]
                result = eval(expression, variables)
                output.append(f"{variables['__LINE__']}: {expression} = {result}")
            else:
                # 各引数に対して処理
                for var_name in args:
                    tracked_variables.add(var_name)
                    if var_name in variables:
                        value = variables[var_name]
                        if macro == 'DI':
                            output.append(f"{variables['__LINE__']}: {var_name} = {value}")
                        elif macro == 'DF':
                            output.append(f"{variables['__LINE__']}: {var_name} = {value:.6f}")
                        elif macro == 'DC':
                            output.append(f"{variables['__LINE__']}: {var_name} = {value}")
                        elif macro == 'DS':
                            output.append(f"{variables['__LINE__']}: {var_name} = {value}")

    return False




def visualize_c_program(content):
    macros, main_content = parse_c_file(content)

    if main_content:
        return simulate_execution(macros, main_content)
    else:
        return ["Failed to parse the C file."]

if __name__ == "__main__":
    test_code = """
#include <stdio.h>

#define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)
#define DF(x) printf("%d: %s = %F\n", __LINE__, #x, x)

int main(void)
{
	int i, n = 3;
	double x = 2.5;
	double ans = 1;

	for (i = 0; i < n; i++) {
		ans = ans * x;
		DI(i); DF(ans); 
	}
	DI(i); DF(ans); 
	
	
	return 0;
}
"""
    # Simulate program execution
    results = visualize_c_program(test_code)
    print("Test results:", results)
    







