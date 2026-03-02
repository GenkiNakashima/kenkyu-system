import json
import subprocess
import os

def compile_and_run_c_program(code):
    # Cコードを一時ファイルに保存
    with open('temp.c', 'w') as f:
        f.write(code)
    
    try:
        # Cプログラムをコンパイル
        subprocess.run(['gcc', 'temp.c', '-o', 'temp_program'], check=True, capture_output=True, text=True)
        
        # コンパイル成功後、プログラムを実行
        result = subprocess.run(['./temp_program'], capture_output=True, text=True)
        return result.stdout
    
    except subprocess.CalledProcessError as e:
        return f"Compilation or execution failed:\n{e.stderr}"
    
    except FileNotFoundError:
        return "GCCコンパイラが見つかりません。"
    
    finally:
        # 一時ファイルを削除
        if os.path.exists('temp.c'):
            os.remove('temp.c')
        if os.path.exists('temp_program'):
            os.remove('temp_program')

def parse_output_to_json(output, line_mapping):
    lines = output.strip().split('\n')
    data = {}

    for line in lines:
        # デバッグ出力の行のみを処理
        if ':' not in line or not any(c.isdigit() for c in line.split(':')[0]):
            continue
            
        parts = line.split(':')
        if len(parts) != 2:
            continue

        try:
            original_line_number = int(parts[0])
        except ValueError:
            continue

        formatted_line_number = next(
            (formatted for original, formatted in line_mapping.items()
             if original == original_line_number), 
            original_line_number
        )
        var_info = parts[1].strip().split('=')
        if len(var_info) != 2:
            continue

        var_name = var_info[0].strip()
        value = var_info[1].strip()

        if formatted_line_number not in data:
            data[formatted_line_number] = []

        # 配列全体か特定の要素か、またはアドレスかを判断
        if var_name.endswith("[]"):  # 任意の配列名の全体を出力
            data[formatted_line_number].append({
                "type": "array_variable",
                "variable": var_name.replace("[]", "").strip(),
                "value": value
            })
        elif var_name.startswith("&") and '[' in var_name and ']' in var_name:
            # 配列の特定の要素のアドレスの場合
            var_name = var_name[1:]  # '&'を取り除いて変数名に
            data[formatted_line_number].append({
                "type": "array_address",
                "variable": var_name,
                "value": value
            })
        elif '[' in var_name and ']' in var_name:
            # 特定の要素番号を持つ配列の場合
            data[formatted_line_number].append({
                "type": "array_element",
                "variable": var_name,
                "value": value
            })
        elif var_name.startswith("&"):
            # 通常のアドレスの場合
            var_name = var_name[1:]  # '&'を取り除いて変数名に
            data[formatted_line_number].append({
                "type": "address",
                "variable": var_name,
                "value": value
            })
        else:
            # ポインタ変数に該当するか確認
            if "0x" in value:
                data[formatted_line_number].append({
                    "type": "pointer_variable",
                    "variable": var_name,
                    "value": value
                })
            else:
                # 通常の変数
                try:
                    # 数値の場合はそのまま保持（フォーマットはgenerate_questionsで行う）
                    try:
                        parsed_value = float(value) if '.' in value else int(value)
                    except ValueError:
                        parsed_value = value
                except ValueError:
                    parsed_value = value

                data[formatted_line_number].append({
                    "type": "normal_variable",
                    "variable": var_name,
                    "value": parsed_value
                })

    return data

def save_execution_data(execution_data, filename='json/execution_data.json'):
    with open(filename, 'w') as f:
        json.dump(execution_data, f, indent=2)
    print(f"Execution data has been saved to {filename}")

if __name__ == "__main__":
    print("This script is not meant to be run directly.")
    print("Import and use its functions in other scripts.")



    

    
    
    
    


