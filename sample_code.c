#include <stdio.h>
#include "debug.h"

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


#include <stdio.h>
#define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

int main() {
	int x=0;
	int i;
    for (i = 1; i <= 20; i++) {
        if (i % 3 == 0) {
            x=x+3;// 3の倍数の場合の処理
        } else {
            x=x+1;// 3の倍数でない場合の処理
        }
    	DI(i); DI(x);
    }
	DI(i);DI(x);
    return 0;
}

#include <stdio.h>

int main() {
    int numbers[] = {10, 20, 30, 40, 50};
    int target = 30;

    for (int i = 0; i < 5; i++) {
        if (numbers[i] == target) {
            printf("ターゲットの値%dが見つかりました。\n", target);
            break;
        }
    }

    return 0;
}

#include <stdio.h>
#include "debug.h"

int main() {
    int n[] = {10, 20, 30, 40, 50};
    int x = 30;
    int t = 0;

    DIA(n,5);
    for (int i = 0; i < 5; i++) {
        if (n[i] == x) {
            t = 1;
            break;
        }
    }
	DI(t);
    return 0;
}

#include <stdio.h>
#include "debug.h"

int main(void)
{
    int a[4] = {4, 8, 3, 5};
    int t, i;

    for (i = 0; i < 3; i++) {
	if (a[i] > a[i+1]) {
	    t = a[i]; a[i] = a[i+1]; a[i+1] = t;
	}
	DI(a[i]); DI(a[i+1]);DI(i);
    }
    DIA(a,4);DI(i);
    
    
    
    return 0;
}
