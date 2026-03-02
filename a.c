#include <stdio.h>
#include "debug.h"
int main(void)
{
    char s[] = "LiSA";  
    int i;

    for (i = 0; s[i] != '\0'; i++) {
        DS(s[i]);  
        if ('a' <= s[i] && s[i] <= 'z') {
            s[i] = s[i] - 'a' + 'A';  
        }
        if ('A' <= s[i] && s[i] <= 'Z') {
            s[i] = s[i] - 'A' + 'a';  
        }
        DS(s[i]);  
    }

    DIA_CHAR_ARRAY(s, 5);  

    return 0;
}