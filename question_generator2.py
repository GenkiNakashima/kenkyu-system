import re
from collections import defaultdict
from code_clean import process_macros_and_add_comments
from typing import List, Tuple, Dict

def parse_output(output: List[str]) -> Tuple[Dict[str, List[Tuple[int, str, int]]], int]:
    """
    Parse the output to extract variable values along with their line numbers and iterations.

    Args:
        output (List[str]): The output from simulating the C program.

    Returns:
        Tuple[Dict[str, List[Tuple[int, str, int]]], int]: A dictionary mapping variable names to their values
        with corresponding iterations and line numbers, and the total number of iterations.
    """
    variables = defaultdict(list)
    current_iteration = 0
    current_line = 0
    in_loop = False
    
    for line in output:
        current_line += 1  # Track line numbers based on output lines

        if "Loop started" in line:
            in_loop = True
            current_iteration = 1  # Start from 1 for readability
        elif "Loop ended" in line:
            in_loop = False
        elif "=" in line:
            parts = line.split("=")
            if len(parts) == 2:
                var_name = parts[0].split(":")[-1].strip()
                value = parts[1].strip()
                if in_loop:
                    if var_name == 'i':
                        current_iteration = int(value) + 1  # Increment by 1 to indicate the next iteration
                    variables[var_name].append((current_iteration, value, current_line))
                else:
                    variables[var_name].append((-1, value, current_line))  # -1 indicates outside loop

    return variables, current_iteration

def parse_modified_code(modified_content: str) -> List[Tuple[int, str, str]]:
    """
    Parse the modified C code content to identify lines where macros were replaced with comments.

    Args:
        modified_content (str): The modified C code with comments in place of macros.

    Returns:
        List[Tuple[int, str, str]]: A list of tuples containing the line number, loop/function context, and comment label (e.g., 'A', 'B').
    """
    macro_replacements = []
    lines = modified_content.splitlines()

    for line in lines:
        match = re.match(r'^\s*(\d+):.*\/\*\s*\((\w)\)\s*\*\/', line)
        if match:
            line_number = int(match.group(1))
            label = match.group(2)
            
            # Extract context from the line for more meaningful questions (e.g., is it in a loop or function?)
            context = "GLOBAL"  # Default to global scope
            if "for" in line:
                context = "for loop"
            elif "FUNC" in line:
                context = "function"

            macro_replacements.append((line_number, context, label))

    return macro_replacements

def generate_problems_from_modified_code(modified_content: str, simulation_output: List[str]) -> List[Tuple[str, str]]:
    """
    Generate problems based on the modified C code and the simulated execution output.

    Args:
        modified_content (str): The modified C code with comments replacing macros.
        simulation_output (List[str]): The output from simulating the C program execution.

    Returns:
        List[Tuple[str, str]]: A list of problems and their corresponding answers.
    """
    # Parse the modified code to find macro replacements
    macro_replacements = parse_modified_code(modified_content)
    
    # Parse simulation output to track variable states
    variables, total_iterations = parse_output(simulation_output)

    problems = []
    

    # Generate questions based on macro replacement points
    for line_number, context, label in macro_replacements:
        if label == 'B':
            continue

        for iteration in range(1, total_iterations + 1):
            values = []
            for var in variables.keys():
                value_info = next((x for x in variables[var] if x[0] == iteration), None)
                if value_info:
                    value = value_info[1]
                    values.append(f"{var} = {value}")
            
            if values:
                problem = f"{line_number}行目の({label})時点でのfor文の{iteration}回目の繰り返しにおける{' と '.join(variables.keys())}の値は何ですか？"
                answer = ", ".join(values)
                problems.append((problem, answer))

    # Generate problem for values after the loop
    after_loop_values = []
    for var in variables.keys():
        last_value = variables[var][-1][1]  # Get the last recorded value regardless of iteration
        after_loop_values.append(f"{var} = {last_value}")
    
    if after_loop_values:
        problem = f"forループが終了した後の{line_number}行目の({label})時点での{' と '.join(variables.keys())}の最終的な値は何ですか？"
        answer = ", ".join(after_loop_values)
        problems.append((problem, answer))
    return problems

# # Example usage
# if __name__ == "__main__":
#     # Simulated output from processing the modified code
#     modified_code = process_macros_and_add_comments("""
# #include <stdio.h>

# #define DI(x) printf("%d: %s = %d\n", __LINE__, #x, x)
# #define DF(x) printf("%d: %s = %F\n", __LINE__, #x, x)

# int main(void)
# {
#     int i, n = 3;
#     double x = 2.5;
#     double ans = 1;

#     for (i = 0; i < n; i++) {
#         ans = ans * x;
#         DI(i); DF(ans); 
#     }
#     DI(i); DF(ans); 

#     return 0;
# }
# """)
    
#     # Simulated output from visualizing the C program execution
#     simulation_output = [
#         "1: Loop started",
#         "2: i = 0",
#         "3: ans = 2.5",
#         "4: Loop ended. Variables state:",
#         "5: i = 3",
#         "6: ans = 15.625"
#     ]

#     # Generate problems
#     problems = generate_problems_from_modified_code(modified_code, simulation_output)
#     for problem, answer in problems:
#         print(f"Q: {problem}")
#         print(f"A: {answer}\n")

