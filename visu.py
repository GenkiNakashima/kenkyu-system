# import subprocess
# import json
# from parse_output import parse_output_to_json, save_execution_data
# from generate_questions import load_question_patterns, generate_questions, save_generated_questions

# def compile_and_run_c_program(file_path):
#     try:
#         subprocess.run(['gcc', file_path, '-o', 'temp_program'], check=True)
#         result = subprocess.run(['./temp_program'], capture_output=True, text=True)
#         return result.stdout
#     except subprocess.CalledProcessError:
#         return "Compilation failed."
#     except FileNotFoundError:
#         return "GCC compiler not found."

# def main():
#     c_file_path = 'target.c'

#     # Compile and run the C program
#     c_output = compile_and_run_c_program(c_file_path)

#     # Parse the output
#     execution_data = parse_output_to_json(c_output)
#     save_execution_data(execution_data)

#     # Load question patterns and generate questions
#     question_patterns = load_question_patterns()
#     questions = generate_questions(execution_data, question_patterns)
#     save_generated_questions(questions)

#     # Display questions and check answers
#     for i, (question, answer) in enumerate(questions, 1):
#         print(f"\n質問 {i}: {question}")
#         user_answer = input("あなたの答え: ")
#         print(f"正解: {answer}")
#         print("正解!" if user_answer.strip() == answer.strip() else "不正解。")

# if __name__ == "__main__":
#     main()


import json
import os
from parse_output import process_c_code
from generate_questions import load_question_patterns, generate_questions
from c_parser import analyze_code_structure, clean_code

def load_c_code(filename):
    try:
        with open(filename, 'r') as f:
            return f.read()
    except FileNotFoundError:
        print(f"Error: File '{filename}' not found.")
        return None

def display_questions(questions):
    for i, (question, answer) in enumerate(questions, 1):
        print(f"Question {i}: {question}")
        user_answer = input("Your answer: ")
        if user_answer.strip() == answer.strip():
            print("Correct!")
        else:
            print(f"Incorrect. The correct answer is: {answer}")
        print()
        
        if i < len(questions):
            continue_input = input("Press Enter to continue to the next question, or type 'q' to quit: ")
            if continue_input.lower() == 'q':
                break
        print()

def main():
    # Step 1: Load the C code
    c_code = load_c_code('sample_code.c')
    if c_code is None:
        return

    print("Loaded C code:")
    print(c_code)
    print()

    try:
        # Step 2: Process the C code
        execution_data, cleaned_code, line_mapping, comment_mapping = process_c_code(c_code)
        
        if execution_data is None:
            print("Failed to process the C code. Please check the error message above.")
            return

        print("Cleaned C code:")
        print(cleaned_code)
        print()

        print("Debug: Execution data:")
        print(json.dumps(execution_data, indent=2))
        print()

        print("Debug: Line mapping:")
        print(json.dumps(line_mapping, indent=2))
        print()

        print("Debug: Comment mapping:")
        print(json.dumps(comment_mapping, indent=2))
        print()

        # Step 3: Load question patterns
        question_patterns = load_question_patterns()

        print("Debug: Question patterns:")
        print(json.dumps(question_patterns, indent=2))
        print()

        # Step 4: Generate questions
        questions = generate_questions(execution_data, question_patterns, comment_mapping, c_code, cleaned_code)
        
        # Step 5: Display questions and check answers
        if questions:
            display_questions(questions)
            print("All questions have been answered or quiz ended.")
        else:
            print("No questions were generated. Please check your code and question patterns.")
    
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
