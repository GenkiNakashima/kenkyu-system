// #include <stdio.h>
// // マクロ定義: 行番号と変数名を自動的に渡す
// #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

// int main() {
//     int number = 120;
//     int i;

//     // 素因数分解
//     for (i = 2; number > 1; i++) {
//         if (number % i == 0) {
            
//             number /= i;
//             // DI(i); DI(number);  // number の値が変化した後の i と number の値を表示
//             i--; // 同じ因数で割れる限り割り続けるため
//         }
//         DI(i); DI(number);
//     }

//     DI(i); DI(number);   // ループ終了時の i と number の値を表示
    
//     return 0;
// }

// #include <stdio.h>

// // 1文字の値を表示するマクロ
// #define DS(x) printf("%d: %s = %c\n", __LINE__, #x, x)

// // 文字列（char配列）の内容を表示するマクロ
// #define DIA_CHAR_ARRAY(x, n) do {printf("%d: %s[] = {", __LINE__, #x); \
//     for (int _i = 0; _i < n; _i++) printf("'%c'%s", x[_i], (_i < n-1) ? ", " : ""); \
//     printf("}\n"); } while(0)

// int main(void)
// {
//     char s[] = "LiSA";  // 文字列の初期化
//     int i;

//     // 文字列を1文字ずつ処理
//     for (i = 0; s[i] != '\0'; i++) {
//         DS(s[i]);  // 現在の文字を表示
//         if ('a' <= s[i] && s[i] <= 'z') {
//             s[i] = s[i] - 'a' + 'A';  // 小文字を大文字に変換
//         }
//         if ('A' <= s[i] && s[i] <= 'Z') {
//             s[i] = s[i] - 'A' + 'a';  // 大文字を小文字に変換
//         }
//         DS(s[i]);  // 変換後の文字を表示
//     }

//     DIA_CHAR_ARRAY(s, 5);  // 文字配列の全体を表示

//     return 0;
// }

// #include <stdio.h>

// int main(void) {
//     int arr[] = {10, 20, 30, 40, 50};
//     int *p = arr;  // 配列の最初の要素のアドレスをポインタpに代入

//     for (int i = 0; i < 5; i++) {
//         printf("arr[%d] = %d, *(p + %d) = %d\n", i, arr[i], i, *(p + i));
//     }

//     return 0;
// }

// #include <stdio.h>
// #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

// int main() {
//     int num=7,i;
//     int x=0;  

  
//         for (i = 1; i <= num; i++) {
//              /* A:9行目 */
//              if (i % 2 != 0) {
//                   x=x+i; /* B:11行目 */
                 
//             }
//               DI(i);DI(x);/*C :13行目*/
//         }
          
// }

// #include <stdio.h>
// #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

// int main() {
// 	int x=0;
// 	int i;
//     for (i = 1; i <= 20; i++) {
//         if (i % 3 == 0) {
//             x=x+3;// 3の倍数の場合の処理
//         } else {
//             x=x+1;// 3の倍数でない場合の処理
//         }
//     	DI(i); DI(x);
//     }
// 	DI(i);DI(x);
//     return 0;
// }

// #include <stdio.h>
// #include "debug.h"

// int main() {
//     int num = 60;  // 素因数分解したい数
//     int factor = 2; // 素因数の候補

//     while (num > 1) {
//         if (num % factor == 0) {
//             num /= factor;
            
//         } else {
//             factor++;
//         }
//         DI(num);DI(factor);
//     }
//     DI(num);DI(factor);
//     return 0;
// }

#include <stdio.h>
#include <stdbool.h>
#include "debug.h"

int main() {
    int values[] = {10, 20, 30, 40, 50, 100, 60, 70}; // 配列データ
    int length = 10;
    int i = 0;

    // 継続条件: インデックスが配列の長さより小さい間ループを続ける
    while (i < length) {
        // break 条件: 配列の値が100の場合にループを終了
        if (values[i] == 100) {
            break;
        }
     
        // 配列の値に対する処理（ここでは出力をしない）
        i++;
        DI(i);DI(values[i]);
    }
    DI(i);DIA(values,6);
    return 0;
}

#include <stdio.h>
#include "debug.h"

int main() {
    int n[] = {10, 20, 30, 40, 50};
    int x = 30;
    int t = 0;
    int i;

    for (i = 0; i < 5; ++i) {
        if (n[i] == x) {
            t = 1;
            break;
        }
    }

    DI(t);DI(i);DI(n[i]);

    return 0;
}
