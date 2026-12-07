# Novel agent 项目长期备忘

## 用户创作偏好（长期有效）
- 小说叙事必须强化主角心理描写：内心独白、思考过程、情绪反应、面对事件的即时判断与感受。
- 关键行动必须有心理依据——读者要能回答"他在做什么"和"他为什么这么做、此刻在想什么"，禁止动机悬空的动作戏。
- 心理描写要自然融入情节，与动作、对话穿插呈现，禁止脱离剧情的大段静态独白；目标是读者代入感与情感共鸣。
- 已固化为 writer.yaml 铁律 14 四类心理在场 + editor.yaml psych_depth 诊断（V2.9 及其后续增量）。

## 项目关键事实
- 项目：中文网文生成流水线（IdeaAgent → Outline → Writer → Editor → 门禁 → Publisher）。
- 当前在写 Book #9《规则怪谈：死者的笔迹》（主角池聿，法医，规则怪谈题材）。
- V2.9（2026-09-12）针对"文字冰冷"做系统级修复：情绪外化+心理在场双要求、psych_depth 触发 style_1 定向 pass、压缩 pass 保护心理节拍、恐怖氛围三件套（具体感官+日常细节失灵+即时心理反应）。
- 字数约束：max_words 3500，hard_over_ratio 1.15（4025 触发压缩）。
- 测试纪律：./venv/Scripts/python.exe -m unittest discover -s tests -q（未装 pytest）；测试零真实 LLM 调用。

## 环境踩坑（Windows Git Bash）
- /tmp 映射到 C:\Users\Siri\AppData\Local\Temp，但 Windows Python 把 /tmp/x.py 解析为 d:\tmp\x.py——临时脚本必须放项目内绝对路径再运行。
- grep 命令对中文路径失败——用 Glob/Grep/Read 工具或 Python 处理含中文路径的文件。
