try:
    import fitz  # PyMuPDF
except ImportError:
    import pymupdf as fitz  # PyMuPDF alternative import
import pdfplumber
from PIL import Image
import os
from typing import List, Dict, Any
from src.config import EXTRACTED_IMAGES_DIR


class PDFParser:
    """PDF解析器：提取文本、图片、位置信息"""

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path
        self.doc = fitz.open(pdf_path)
        self.pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]

    def parse(self) -> Dict[str, Any]:
        """解析PDF，返回所有内容块"""
        result = {
            "text_blocks": [],
            "images": [],
            "tables": []
        }

        for page_num in range(len(self.doc)):
            # 提取文本块
            text_blocks = self._extract_text_blocks(page_num)
            result["text_blocks"].extend(text_blocks)

            # 提取图片
            images = self._extract_images(page_num)
            result["images"].extend(images)

            # 提取表格
            tables = self._extract_tables(page_num)
            result["tables"].extend(tables)

        return result

    def _extract_text_blocks(self, page_num: int) -> List[Dict[str, Any]]:
        """提取页面中的文本块，保留位置信息"""
        page = self.doc[page_num]
        blocks = page.get_text("dict")["blocks"]

        text_blocks = []
        for block in blocks:
            if block.get("type") == 0:  # 文本块
                text_content = ""
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text_content += span.get("text", "")
                    text_content += "\n"

                if text_content.strip():
                    text_blocks.append({
                        "content": text_content.strip(),
                        "page": page_num + 1,
                        "bbox": block["bbox"],  # [x0, y0, x1, y1]
                        "font_size": self._get_avg_font_size(block),
                        "block_type": "text"
                    })

        return text_blocks

    def _get_avg_font_size(self, block: Dict) -> float:
        """获取文本块的平均字体大小"""
        sizes = []
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                sizes.append(span.get("size", 12))
        return sum(sizes) / len(sizes) if sizes else 12

    def _extract_images(self, page_num: int) -> List[Dict[str, Any]]:
        """提取页面中的图片"""
        page = self.doc[page_num]
        images = []

        image_list = page.get_images(full=True)
        for img_index, img_info in enumerate(image_list):
            xref = img_info[0]
            base_image = self.doc.extract_image(xref)

            # 保存图片
            image_filename = f"{self.pdf_name}_page{page_num+1}_img{img_index+1}.png"
            image_path = os.path.join(EXTRACTED_IMAGES_DIR, image_filename)

            with open(image_path, "wb") as img_file:
                img_file.write(base_image["image"])

            # 获取图片在页面中的位置
            img_rects = page.get_image_rects(xref)
            bbox = img_rects[0] if img_rects else [0, 0, 0, 0]

            images.append({
                "image_path": image_path,
                "page": page_num + 1,
                "bbox": list(bbox),
                "block_type": "image"
            })

        return images

    def _extract_tables(self, page_num: int) -> List[Dict[str, Any]]:
        """提取页面中的表格"""
        tables = []

        with pdfplumber.open(self.pdf_path) as pdf:
            page = pdf.pages[page_num]
            page_tables = page.extract_tables()

            for table_index, table_data in enumerate(page_tables):
                if table_data:
                    tables.append({
                        "content": table_data,
                        "page": page_num + 1,
                        "bbox": [0, 0, 0, 0],  # pdfplumber不直接提供bbox
                        "block_type": "table"
                    })

        return tables

    def close(self):
        """关闭PDF文档"""
        self.doc.close()
