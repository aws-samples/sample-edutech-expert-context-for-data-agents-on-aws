"""Seeded distractor documents: other grades' schedules and product sheets, campus meeting minutes and office notices.

They make finding the right document part of the task. None of them holds a fact that a question needs. The output is
deterministic and is not kept in git; edu_context.generate writes it.
"""
import random
import shutil
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "docs" / "corpus"

GRADES = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九"}
SUBJECTS = {"M": "数学", "C": "语文", "E": "英语", "P": "物理"}
TOPICS = {
    "M": ["数的认识", "加法和减法", "乘法口诀", "除法", "图形的认识", "测量", "分数", "小数", "统计", "方程", "比和比例",
          "几何证明", "函数初步", "概率", "数学广角"],
    "C": ["识字写字", "古诗诵读", "阅读理解", "习作", "口语交际", "文言文", "名著导读", "修辞手法", "说明文", "议论文"],
    "E": ["字母与发音", "日常对话", "词汇拓展", "语法：一般现在时", "语法：过去时", "阅读理解", "写作", "听力训练", "完形填空"],
    "P": ["机械运动", "声现象", "光现象", "质量与密度", "力", "压强", "浮力", "功和机械能", "电路"],
}
TERMS = [("SUM", "暑期", 4), ("AUT", "秋季", 8), ("WIN", "寒假", 3), ("SPR", "春季", 8)]
YEARS = [2023, 2024, 2025, 2026]
CORE_GRADE, CORE_SUBJECT, CORE_YEAR, CORE_TERMS = 3, "M", 2026, {"SUM", "AUT"}
GOALS = ["理解并掌握", "能够运用", "初步认识", "熟练掌握", "巩固复习", "拓展提升"]
FOCUS = ["概念辨析", "易错题型归纳", "方法迁移", "规范书写", "审题习惯", "综合应用", "分层练习"]
HOMEWORK = ["练习册对应页", "错题本整理", "分层作业 A/B 卷", "口算 20 题", "朗读打卡", "单元小结思维导图", "无"]
TOPICS_MEETING = ["家长反馈换老师后作业量变化", "直播课卡顿", "培优班测评通过率偏低", "暑期集训排课冲突", "教材版本切换",
                  "新讲义的使用情况", "加开周末班", "月报口径和看板不同", "期末复习安排", "续费话术更新", "退费申请处理时效",
                  "班主任回访覆盖率", "试听课转化", "教室容量调整", "双师课堂设备故障"]
OWNERS = ["续费组", "教务", "教研", "校区负责人", "财务", "班主任团队", "市场部"]
ACTIONS = ["说明情况，下周跟进", "提出方案待评审", "已处理完毕", "需要总部协调", "收集家长意见后再定", "本周内给出数据"]
CAMPUSES = ["海淀", "朝阳", "浦东", "徐汇", "天河", "南山", "武侯", "西湖"]


def schedule_doc(r, year, term, grade, subj):
    code, name, weeks = term
    units = r.sample(TOPICS[subj], k=min(len(TOPICS[subj]), max(3, weeks - 1)))
    rows = []
    for w in range(1, weeks + 1):
        u = units[min(len(units) - 1, (w - 1) * len(units) // weeks)]
        rows.append(f"| {w} | 第 {units.index(u) + 1} 单元 {u} | {r.choice(GOALS)}{u}；重难点：{r.choice(FOCUS)} | {r.choice(HOMEWORK)} |")
    return (f"# {year} 年{name}{GRADES[grade]}年级{SUBJECTS[subj]}教学进度\n\n归口：教务部\n"
            f"适用：全部{GRADES[grade]}年级{SUBJECTS[subj]}班级，主讲老师按此进度备课\n\n"
            f"每周一次巩固练习，{r.choice([10, 12, 15])} 题，其中约{r.choice(['四分之一', '三分之一', '五分之一'])}是复习题。\n\n"
            f"## {name}班（{year}-{code}，{weeks} 周）\n\n| 周 | 讲授内容 | 教学目标 | 课后作业 |\n|---|---|---|---|\n" + "\n".join(rows) + "\n\n"
            + "\n".join(f"- 第 {w} 周{r.choice(['安排单元小测', '布置实践作业', '家长开放课', '错题回顾'])}。" for w in r.sample(range(1, weeks + 1), k=min(3, weeks)))
            + "\n")


def product_doc(r, year, grade, subj):
    yy = str(year)[2:]
    rows, paths = [], []
    for code, name, _ in TERMS:
        for n, ctype in ((1, "标准班"), (2, "培优班")):
            sku = f"SKU-{yy}{code[0]}-{subj}{grade}-{n:02d}"
            short = f"{GRADES[grade]}{SUBJECTS[subj][0]}{name[0]}{'标' if n == 1 else '培'}"
            rows.append(f"| {sku} | {short} | {year} {name}{GRADES[grade]}年级{SUBJECTS[subj]}{ctype} | {ctype} | P{1 + n + r.randint(0, 1)} |")
            paths.append(short)
    units = len(TOPICS[subj]) // 2 + r.randint(0, 2)
    return (f"# {year} {GRADES[grade]}年级{SUBJECTS[subj]}课程产品说明\n\n归口：产品运营部\n适用：销售话术、交易系统商品配置、续报路径配置\n"
            f"生效：{year} 年 {r.randint(1, 12)} 月 {r.randint(1, 28)} 日\n\n## 产品清单\n\n| 商品编码 | 简称 | 商品名称 | 班型 | 价格档 |\n|---|---|---|---|---|\n"
            + "\n".join(rows) + "\n\n商品编码由交易系统分配，和教研系统的教材、章节编号没有对应关系。\n\n## 教学内容\n\n"
            f"教研系统教材编号 `TB_{r.choice(['PEP', 'BSD', 'SJ'])}_{subj}{grade}{r.choice('AB')}`，共 {units} 个单元。\n\n"
            f"| 班型 | 覆盖单元 |\n|---|---|\n| 标准班 | 第 1 到第 {units - 1} 单元 |\n| 培优班 | 第 1 到第 {units} 单元，最后一单元为拓展 |\n\n"
            "## 续报路径\n\n" + "\n".join(f"- {a} 可续报 {b}" for a, b in zip(paths, paths[2:])) + "\n")


def meeting_doc(r, year, week, campus):
    rate = r.randint(28, 61)
    basis = r.choice(["截至本周的预收数", "财务口径", "上学期同期", "按开课人数算", "看板截图"])
    return (f"# 运营周会纪要（{year} 年第 {week} 周，{campus}校区）\n\n参会：校区负责人、续费组、教务、教研代表\n\n"
            f"## 一、数据\n\n- 三年级数学续费率 {rate}%（{basis}）。\n- 新招生 {r.randint(20, 120)} 人，退班 {r.randint(0, 15)} 人。\n"
            f"- {r.choice(['二', '四', '五'])}年级{r.choice(['语文', '英语', '数学'])}续费率 {r.randint(30, 70)}%。\n\n"
            "## 二、讨论\n\n" + "".join(f"- {r.choice(TOPICS_MEETING)}：{r.choice(OWNERS)}{r.choice(ACTIONS)}。\n" for _ in range(r.randint(4, 9))) + "\n"
            f"## 三、待办\n\n- {r.choice(['续费组', '教务', '教研'])}在下周会前{r.choice(['给出名单人数', '复核数据', '补充原因分析', '联系家长回访'])}。\n")


SUPERSEDED = {  # last year's versions of two real documents
    "ops/2025暑秋三年级数学教学进度.md": """# 2025 年暑期、秋季三年级数学教学进度

归口：教务部
适用：全部三年级数学班级，主讲老师按此进度备课
教材：人教版三年级上册（教研系统 `TB_PEP_G3A`）

## 秋季班（2025-AUT，8 周）

| 周 | 讲授章节 | 培优班加讲 |
|---|---|---|
| 1 | CH01 万以内的加法和减法 | |
| 2 | CH02 倍的认识 | |
| 3 | CH03 多位数乘一位数 | |
| 4 | CH04 长方形和正方形 | |
| 5 | CH05 分数的初步认识 | |
| 6 | CH05 分数的初步认识 | CH07 数学广角—集合 |
| 7 | CH06 时间与测量 | CH07 数学广角—集合 |
| 8 | 期末复习 | |
""",
    "products/2025秋季三年级数学课程产品说明.md": """# 2025 秋季三年级数学课程产品说明

归口：产品运营部
生效：2025 年 8 月 10 日

## 产品清单

| 商品编码 | 简称 | 商品名称 | 班型 | 价格档 |
|---|---|---|---|---|
| SKU-25A-M3-01 | 三数秋标 | 2025 秋季三年级数学标准班 | 标准班 | P2 |
| SKU-25A-M3-02 | 三数秋培 | 2025 秋季三年级数学培优班 | 培优班 | P3 |

## 教学内容

| 班型 | 覆盖章节 |
|---|---|
| 标准班 | 第 1 章到第 7 章 |
| 培优班 | 第 1 章到第 7 章，加思维拓展专题 |
""",
}


def unrelated_doc(r, i):
    kind = r.choice(["考勤制度", "差旅报销", "校区消防演练通知", "办公用品申领", "年假安排", "教师培训通知", "家长开放日安排"])
    body = "\n".join(f"{k + 1}. {r.choice(['按公司规定执行', '由校区行政负责', '需提前三个工作日申请', '以 OA 审批为准', '逾期不予受理', '具体时间另行通知'])}。"
                     for k in range(r.randint(12, 30)))
    return f"# {kind}（{r.choice(CAMPUSES)}校区，第 {i} 号）\n\n归口：{r.choice(['人力资源部', '行政部', '校区办公室'])}\n\n{body}\n"


def build(seed):
    r = random.Random(seed)  # nosec B311: repeatable sample data, not a secret
    docs = dict(SUPERSEDED)  # relative path under corpus/ -> text
    for year in YEARS:
        for grade in GRADES:
            for subj in SUBJECTS:
                if subj == "P" and grade < 8:
                    continue
                for term in TERMS:
                    if (grade, subj, year) == (CORE_GRADE, CORE_SUBJECT, CORE_YEAR) and term[0] in CORE_TERMS:
                        continue  # the real schedule is the core doc
                    docs[f"ops/{year}{term[1]}{GRADES[grade]}年级{SUBJECTS[subj]}教学进度.md"] = schedule_doc(r, year, term, grade, subj)
                if (grade, subj, year) != (CORE_GRADE, CORE_SUBJECT, CORE_YEAR):
                    docs[f"products/{year}{GRADES[grade]}年级{SUBJECTS[subj]}课程产品说明.md"] = product_doc(r, year, grade, subj)
    for year in (2024, 2025, 2026):
        for week in range(1, 53):
            for campus in CAMPUSES:
                docs[f"meetings/{year}-W{week:02d}-{campus}.md"] = meeting_doc(r, year, week, campus)
    for i in range(1, 1001):
        docs[f"admin/notice-{i:04d}.md"] = unrelated_doc(r, i)
    return docs


def main(seed=20261207):
    docs = build(seed)
    shutil.rmtree(OUT, ignore_errors=True)
    for rel, text in docs.items():
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
        (OUT / rel).write_text(text, encoding="utf-8")
    print(f"wrote {len(docs)} documents to {OUT}")
