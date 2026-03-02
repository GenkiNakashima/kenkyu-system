import re

def create_user_friendly_code(content):
    lines = content.splitlines()
    user_friendly_lines = []
    macro_count = 0
    line_mapping = {}
    comment_mapping = {}
    original_line_number = 1
    formatted_line_number = 1
    
    for line in lines:
        stripped_line = line.strip()
        
        # Skip debug.h include
        if stripped_line == '#include "debug.h"':
            original_line_number += 1
            continue
        
        # Keep other include statements
        if stripped_line.startswith("#include"):
            user_friendly_lines.append(line)
            line_mapping[original_line_number] = formatted_line_number
            original_line_number += 1
            formatted_line_number += 1
            continue
        
        # Remove macro definitions
        if (re.match(r'#define\s+D[ISFP]\s*\(.*\)', stripped_line) or 
            re.match(r'#define\s+DIA_CHAR_ARRAY\s*\(.*\)', stripped_line) or 
            re.match(r'#define\s+DIA\s*\(.*\)', stripped_line)):
            original_line_number += 1
            continue
        
        # Replace both types of macro calls with comments
        if (re.search(r'D[ISFP]\(.*\);', stripped_line) or 
            re.search(r'DIA_CHAR_ARRAY\s*\(.*\);', stripped_line) or 
            re.search(r'DIA\s*\(.*\)', stripped_line)):
            macro_count += 1
            comment_letter = chr(ord('A') + macro_count - 1)
            comment = f"/*({comment_letter})*/".rjust(len(line))
            user_friendly_lines.append(comment)
            line_mapping[original_line_number] = formatted_line_number
            comment_mapping[formatted_line_number] = comment_letter
            original_line_number += 1
            formatted_line_number += 1
        else:
            user_friendly_lines.append(line)
            line_mapping[original_line_number] = formatted_line_number
            original_line_number += 1
            formatted_line_number += 1
    
    return "\n".join(user_friendly_lines), line_mapping, comment_mapping





