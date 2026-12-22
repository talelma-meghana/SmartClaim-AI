import logging
import os

from flask import Flask, jsonify, request
from app.services.pdf_service import MAX_PDF_BYTES, MAX_UPLOAD_MB
from app.services.policy_analysis import analyze_policy
from app.services.gemini_service import GeminiServiceError, ask_gemini
from app.services.pdf_service import PDFProcessingError, extract_text_from_pdf
from app.services.ocr_service import extract_with_ocr

app = Flask(__name__, static_folder="app/static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = MAX_PDF_BYTES + 1024 * 1024  # multipart boundary overhead
app.config["UPLOAD_FOLDER"] = os.getenv("UPLOAD_FOLDER", os.path.join(os.path.dirname(__file__), "data", "uploads"))
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

from app.models.database import init_db
from app.routes.claim_routes import bp as claim_bp
from app.routes.dashboard_routes import bp as dashboard_bp
from app.routes.document_routes import bp as document_bp
from app.routes.review_routes import bp as review_bp

init_db()
app.register_blueprint(claim_bp)
app.register_blueprint(document_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(review_bp)


@app.errorhandler(413)
def payload_too_large(_error):
    return jsonify({"success": False, "error": f"Upload exceeds the {MAX_UPLOAD_MB} MB file limit."}), 413


@app.route("/")
def home():
    return app.send_static_file("index.html")


@app.route("/api/ask", methods=["POST"])
def ask():
    try:
        data = request.get_json(silent=True)

        if not data or not data.get("prompt"):
            return jsonify({
                "error": "Prompt is required"
            }), 400

        prompt = data["prompt"]
        answer = ask_gemini(prompt)

        return jsonify({
            "success": True,
            "answer": answer
        })

    except GeminiServiceError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503
    except Exception:
        app.logger.exception("Gemini request failed")
        return jsonify({
            "success": False,
            "error": "Unable to process your request"
        }), 500


@app.route("/api/extract", methods=["POST"])
def extract_document():

    try:
        # Step 1: Receive uploaded PDF
        uploaded_file = request.files.get("file")

        if not uploaded_file:
            return jsonify({
                "error": "No file uploaded"
            }), 400

        # Step 2: Validate file extension
        if not uploaded_file.filename or not uploaded_file.filename.lower().endswith(".pdf"):
            return jsonify({
                "error": "Only PDF files are supported"
            }), 400

        # Step 3: Read PDF bytes
        pdf_bytes = uploaded_file.read()

        # Step 5: Extract PDF text
        pages = extract_text_from_pdf(pdf_bytes)

        if not any(page["text"] for page in pages):
            pages = extract_with_ocr(pdf_bytes)

        # Step 6: Check whether text was extracted
        if not any(page["text"] for page in pages):
            return jsonify({
                "error": "No text could be extracted from the PDF, including OCR."
            }), 422

        # Step 7: Return extracted information
        analysis = analyze_policy(pages)

        return jsonify({
            "success": True,
            "total_pages": len(pages),
            "extracted_content": pages,
            "policy_analysis": analysis,
        })

    except PDFProcessingError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503
    except GeminiServiceError as exc:
        return jsonify({"success": False, "error": str(exc)}), 503

    except Exception:
        app.logger.exception("PDF extraction failed")

        return jsonify({
            "success": False,
            "error": "Unable to process PDF"
        }), 500

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
