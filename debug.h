#define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)

#define DIA(x,n) do {printf("%d: %s[] = {", __LINE__, #x); \
	for (int _i = 0; _i < n; _i++) printf("%d%s", x[_i], (_i < n-1) ? ", " : ""); \
	printf("}\n"); } while(0)


#define DS(x) printf("%d: %s = %c\n", __LINE__, #x, x)

#define DIA_CHAR_ARRAY(x, n) do {printf("%d: %s[] = {", __LINE__, #x); \
    for (int _i = 0; _i < n; _i++) printf("'%c'%s", x[_i], (_i < n-1) ? ", " : ""); \
    printf("}\n"); } while(0)    

#define DF(x) printf("%d: %s = %F\n", __LINE__, #x, x)    

#define DP(x) printf("%d: %s = %p\n", __LINE__, #x, x) /* ポインタ */

/* ポインタが指し示す先の値を表示 */
#define DPV(ptr) printf("%d: *%s = %d\n", __LINE__, #ptr, *(ptr))