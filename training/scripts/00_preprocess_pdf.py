import argparse
import hashlib
import json
from pathlib import Path
import fitz  # PyMuPDF

def extract_pdf_figures(topic: str, min_w: int = 140, min_h: int = 110) -> None:
    in_dir = Path("training/inputs") / topic
    fig_dir = Path("static/diagrams") / topic
    manifest_path = Path("training/artifacts") / topic / "extracted_figures.jsonl"

    fig_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    saved = 0
    with manifest_path.open("w", encoding="utf-8") as mf:
        for pdf_path in sorted(in_dir.glob("*.pdf")):
            doc = fitz.open(str(pdf_path))
            for page_idx, page in enumerate(doc):
                page_num = page_idx + 1
                page_rect = page.rect

                # 1. Extract embedded raster images on the page
                for img_idx, img_info in enumerate(page.get_images(full=True)):
                    xref = img_info[0]
                    rects = page.get_image_rects(xref)
                    for r_idx, rect in enumerate(rects):
                        if rect.width < min_w or rect.height < min_h:
                            continue
                        # Skip full-page background scans
                        if rect.width > page_rect.width * 0.9 and rect.height > page_rect.height * 0.9:
                            continue

                        clip = rect + (-8, -8, 8, 8)  # 8pt padding around axes labels
                        clip.intersect(page_rect)
                        pix = page.get_pixmap(clip=clip, dpi=200)
                        h = hashlib.sha256(f"{pdf_path.name}:{page_num}:{xref}:{r_idx}".encode()).hexdigest()[:12]
                        fname = f"{pdf_path.stem}_p{page_num}_fig{h}.png"
                        out_img = fig_dir / fname
                        pix.save(str(out_img))

                        mf.write(json.dumps({
                            "source_pdf": pdf_path.name,
                            "page": page_num,
                            "diagram_path": f"/static/diagrams/{topic}/{fname}",
                            "bbox": [round(clip.x0, 1), round(clip.y0, 1), round(clip.x1, 1), round(clip.y1, 1)],
                            "verified": False,
                        }) + "\n")
                        saved += 1

    print(f"Extracted {saved} candidate figures to {fig_dir} (manifest: {manifest_path})")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    args = parser.parse_args()
    extract_pdf_figures(args.topic)
