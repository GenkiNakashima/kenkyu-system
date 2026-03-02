import subprocess
import os

def compile_and_run_c_program():
    code = """
    #include <stdio.h>

    #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)
   

    int main() {
        int number = 120;
        int i;

        // 素因数分解
        for (i = 2; number > 1; i++) {
            if (number % i == 0) {
                
                number /= i;
                DI(i); DI(number);  // number の値が変化した後の i と number の値を表示
                i--; // 同じ因数で割れる限り割り続けるため
            }
        }

        DI(i); DI(number);   // ループ終了時の i と number の値を表示
        printf("\n");  // 最後に改行を入れる
        return 0;
    }
    """
    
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
        # コンパイルまたは実行中にエラーが発生した場合のエラーメッセージ
        return f"Compilation or execution failed:\n{e.stderr}"
    
    except FileNotFoundError:
        # GCCコンパイラが見つからない場合
        return "GCC compiler not found."
    
    finally:
        # 一時ファイルを削除
        if os.path.exists('temp.c'):
            os.remove('temp.c')
        if os.path.exists('temp_program'):
            os.remove('temp_program')


# 実行例
output = compile_and_run_c_program()
print(output)
