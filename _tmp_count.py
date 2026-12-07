# -*- coding: utf-8 -*-
"""统计番茄优化版每章字数（去除空白字符）"""
import re, io

path = r"D:\Project\Novel agent\novels\规则怪谈：死者的笔迹\规则怪谈：死者的笔迹_番茄优化版.md"
with io.open(path, "r", encoding="utf-8") as f:
    text = f.read()

# 只统计正文（目录之后）
body_start = text.find("# 第1章 ")
body = text[body_start:] if body_start != -1 else text

chapters = re.split(r"\n(?=# 第\d+章 )", body)
total = 0
for ch in chapters:
    m = re.match(r"# (第\d+章 [^\n]+)", ch)
    title = m.group(1) if m else "(未知)"
    content = ch[m.end():] if m else ch
    n = len(re.sub(r"\s", "", content))
    total += n
    flag = "OK" if 1400 <= n <= 2100 else ("偏短" if n < 1400 else "偏长")
    print(f"{title}\t{n}字\t{flag}")
print(f"正文总计：{total}字")
