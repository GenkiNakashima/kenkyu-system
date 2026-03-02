// #include <stdio.h>
// #define DS(x) printf("%d: %s = %c\n", __LINE__, #x, x)

// int main(void)
// {
//     char s[] = "LiSA";
//     int i;

//     for (i = 0; s[i] != '\0'; i++) {
//         DS(s[i]);
//         if ('a' <= s[i] && s[i] <= 'z') {
//             s[i] = s[i] - 'a' + 'A';
//         }
//         if ('A' <= s[i] && s[i] <= 'Z') {
//             s[i] = s[i] - 'A' + 'a';
//         }
//         DS(s[i]);
//     }

//     printf("%s\n", s); /* 19行目 */

//     return 0;
// }

/*
問題
1. 19行目の文字列sの値を答えよ．

2. for文の繰返し1回目において，
   9行目(A)におけるs[i]と16行目(B)におけるs[i]の値を答えよ．

3. for文の繰返し2回目において，
   9行目(A)におけるs[i]と16行目(B)におけるs[i]の値を答えよ．

4. for文の繰返し3回目において，
   9行目(A)におけるs[i]と16行目(B)におけるs[i]の値を答えよ．
*/

// #include <stdio.h>

// // 変数の値を表示するマクロ
// #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)
// #include "debug.h"
// // 配列の内容を表示するマクロ
// #define DIA(x,n) do {printf("%d: %s[] = {", __LINE__, #x); \
// 	for (int _i = 0; _i < n; _i++) printf("%d%s", x[_i], (_i < n-1) ? ", " : ""); \
// 	printf("}\n"); } while(0)

// int main(void) {
//     int a[5] = {2, 3, 1, 5, 4};  // 配列 a の初期化
//     int max;
    
//     max = a[0];  // 最初の要素を max に設定
//     DI(max);     // max の初期値を出力
    
//     for (int i = 1; i < 5; i++) {
//         if (a[i] > max) {
//             max = a[i];  // 新しい最大値を更新
//         }
//         DI(i);DI(a[i]); DIA(a, 5);DI(max);             // 配列 a の内容を出力
//     }
    
//     DI(max);  // 最終的な max の値を出力
//     return 0;
// }

#include <stdio.h>
#include <stdbool.h>
// 変数の値を表示するマクロ
#define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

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

        DI(i);DI(values[i]);// 配列の値に対する処理（ここでは出力をしない）
        i++;
        
    }
    DI(i);DI(values[i]);
    return 0;
}


