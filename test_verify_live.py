import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from backend.analyze_real_terminal import analyze_real_pdf, print_report

if __name__ == "__main__":
    print("--- RUNNING REAL PDF TERMINAL EVALUATION TEST ---")
    pdf_path = os.path.join(os.path.dirname(__file__), "samples", "sample_resume_ACCEPTED_Sarah_Nguyen.pdf")
    res = analyze_real_pdf(pdf_path)
    print_report(res, None)
