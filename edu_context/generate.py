#!/usr/bin/env python3
"""Synthetic education company whose systems carry quirks that only its teachers know. Group-level rows, no students.

  python -m edu_context.generate     # writes data/*.csv, docs/other/*.md and docs/corpus/, always the same

Five facts are missing from tables and department documents. Each one lives in one teacher note in docs/notes/:
  RENUMBER  东城, 南湖 gave every lecturer a new staff number in October. Nobody was replaced there.
  HANDOUT   Only 标准班 outside 西山 taught from the new unit-5 handout.
  BUNDLE    Autumn+winter bundle buyers have renewed, and rs_xb leaves them out.
  LECTURE1  In autumn the LMS counts the entrance test as lecture 1, so lecture n is textbook unit n-1.
  TWINROOM  双师 classes log corrected answers since September, so their correct rate is not comparable.
"""
import csv
import random
from pathlib import Path

HERE = Path(__file__).parent
SUM, AUT = "2026S", "2026A"
CAMPUSES = ["东城", "南湖", "西山", "北苑"]
RENUMBERED = {"东城", "南湖"}
MODES = ["直播", "双师", "录播"]
UNITS = 6
BAD_UNIT = 5
WEEK_UNITS = {SUM: {1: [1, 2], 2: [3, 4], 3: [5], 4: [5, 6]},
              AUT: {1: [1], 2: [1, 2], 3: [2, 3], 4: [3], 5: [4], 6: [5], 7: [5], 8: [6]}}


def build(seed=20261227):
    r = random.Random(seed)  # nosec B311: repeatable sample data, not a secret
    classes = []
    for ci, campus in enumerate(CAMPUSES):
        for i in range(10):
            kind = "标准班" if i < 7 else "培优班"
            classes.append(dict(campus=campus, kind=kind, mode=MODES[(i + ci) % 3], jw=f"3S-{'ABCD'[ci]}{i + 1:02d}",
                                teacher=f"T{r.randrange(1000, 9999)}", new_handout=kind == "标准班" and campus != "西山",
                                switched=campus not in RENUMBERED and i in (1, 4, 8)))
    crm_ids, lms_ids = r.sample(range(2000, 9000), 80), r.sample(range(80000, 99000), 80)
    crm, jw, lms = [], [], []
    n = 0
    for term in (SUM, AUT):
        for c in classes:
            crm_id, lms_id = f"BJ26{crm_ids[n]}", f"LC-{lms_ids[n]}"
            n += 1
            start = r.randrange(24, 34)
            end = start - r.randrange(1, 5)
            rate = 0.66 + {"东城": -0.05, "北苑": 0.05}.get(c["campus"], 0) + r.gauss(0, 0.03)
            bundle = 0
            if term == AUT:
                rate -= 0.20 * c["new_handout"] + 0.05 * c["switched"]
                bundle = round(end * (0.24 if c["campus"] == "北苑" else 0.05))
            renewed = round(end * rate)
            crm.append(dict(bjbm=crm_id, xq=term, rs_kk=start, rs_qm=end, rs_xb=renewed - bundle, rs_lb=bundle))
            changed = term == AUT and (c["switched"] or c["campus"] in RENUMBERED)
            jw.append(dict(bh=c["jw"], xq=term, crm_bjbm=crm_id, lms_kcid=lms_id, xiaoqu=c["campus"], bx=c["kind"],
                           skxs=c["mode"], zj_gh_ks=c["teacher"], zj_gh_js=f"T{r.randrange(1000, 9999)}" if changed else c["teacher"]))
            for week, units in WEEK_UNITS[term].items():
                rows = [(u + (term == AUT), 0.78 - 0.20 * (term == AUT and u == BAD_UNIT and c["new_handout"])) for u in units]
                if term == AUT and week == 1:
                    rows.insert(0, (1, 0.74))
                for lecture, p in rows:
                    p += {"直播": 0.03, "录播": -0.03}.get(c["mode"], 0) + (0.09 if term == AUT and c["mode"] == "双师" else 0)
                    tries = end * r.randrange(8, 13)
                    lms.append(dict(kcid=lms_id, xq=term, zc=week, js_xh=lecture, zt_cs=tries,
                                    dd_cs=round(tries * min(0.98, p + r.gauss(0, 0.015)))))
    return classes, dict(crm_xq_tj=crm, jw_bjxx=jw, lms_js_zq=lms)


def other_notes(seed=7):
    """Teacher notes about other things: same genre as docs/notes, none touches this autumn's grade 3 math."""
    r = random.Random(seed)  # nosec B311: repeatable sample data, not a secret
    people = ["赵", "钱", "孙", "李", "周", "吴", "郑", "冯", "陈", "褚"]
    courses = ["五年级英语", "四年级语文", "六年级数学", "二年级数学", "初一物理", "五年级数学"]
    items = ["教室投影偏暗，已报修，下周换灯泡。", "有家长问作业量，已在班群统一说明。", "换主讲后前两周家长咨询变多，第三周恢复正常。",
             "新讲义例题偏难，建议加一道过渡题。", "录播课第 3 讲声音偏小，已重新上传。", "两名学员调班，教务当天已改好名单。",
             "续报说明会改到周六上午，出席率比上次高。", "期中测卷印少了十份，临时加印。", "双师课堂网络断过一次，约五分钟。",
             "练习册第 12 页有错别字，已告知教研。", "联报优惠的海报贴在前台，家长问得不多。", "学员迟到较多，建议上课时间后移十分钟。"]
    out = {}
    for i in range(60):
        y, m, d = r.choice([2025, 2026]), r.randrange(3, 12), r.randrange(1, 29)
        who, campus, course = r.choice(people), r.choice(CAMPUSES), r.choice(courses)
        body = "\n".join(f"- {x}" for x in r.sample(items, 3))
        out[f"教师反馈-{y}{m:02d}{d:02d}-{who}老师-{i + 1:02d}.md"] = f"# 教师反馈：{who}老师\n\n{campus}校区，{course}，{y} 年 {m} 月 {d} 日\n\n{body}\n"
    return out


def main():
    from edu_context import corpus
    _, tables = build()
    (HERE / "docs" / "other").mkdir(exist_ok=True)
    for name, rows in tables.items():
        with open(HERE / "data" / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    for name, text in other_notes().items():
        (HERE / "docs" / "other" / name).write_text(text, encoding="utf-8")
    corpus.main()


if __name__ == "__main__":
    main()
