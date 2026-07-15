#!/usr/bin/env python3
"""
PDF内容提取主程序
用法: python scripts/extract_pdf.py <pdf_path> [--no-llm]
"""

import sys
import os
import argparse
from src.extraction.pdf_extractor import PDFExtractor


def main():
    parser = argparse.ArgumentParser(description="PDF内容提取工具")
    parser.add_argument("pdf_path", help="PDF文件路径")
    parser.add_argument("--no-llm", action="store_true", help="不使用LLM进行语义分析")
    parser.add_argument("--output", default=None, help="输出文件名（不含扩展名）")

    args = parser.parse_args()

    # 检查PDF文件是否存在
    if not os.path.exists(args.pdf_path):
        print(f"错误: PDF文件不存在: {args.pdf_path}")
        sys.exit(1)

    # 确定输出文件名
    if args.output:
        output_name = args.output
    else:
        output_name = os.path.splitext(os.path.basename(args.pdf_path))[0]

    # 创建提取器
    use_llm = not args.no_llm
    extractor = PDFExtractor(use_llm=use_llm)

    print("=" * 60)
    print("PDF内容提取工具")
    print("=" * 60)
    print(f"输入文件: {args.pdf_path}")
    print(f"使用LLM: {'是' if use_llm else '否'}")
    print("=" * 60)

    try:
        # 提取内容
        cases = extractor.extract(args.pdf_path)

        # 保存JSON结果
        json_output = f"{output_name}_result.json"
        extractor.save_results(cases, json_output)

        # 生成HTML报告
        html_output = f"{output_name}_report.html"
        extractor.generate_html_report(cases, html_output)

        print("=" * 60)
        print("处理完成!")
        print(f"共提取 {len(cases)} 个病例")
        print("=" * 60)

    except Exception as e:
        print(f"错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
