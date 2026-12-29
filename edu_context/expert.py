"""The five facts as an expert states them, each tied to the field it explains.

Same sentences as the teacher notes. Arm K4 shows them as field comments, arm GR writes them into the graph.
"""
from edu_context.generate import HERE

FIELD = {  # note number -> (table, field, first words of the sentence in that note)
    "61": ("jw_bjxx", "zj_gh_js", "东城和南湖"),
    "62": ("jw_bjxx", "bx", "八月新编"),
    "63": ("crm_xq_tj", "rs_xb", "开学时买了"),
    "64": ("lms_js_zq", "js_xh", "秋季学习平台"),
    "65": ("lms_js_zq", "dd_cs", "各校区的双师班"),
}


def expert_facts():
    """{note number: (table, field, sentence, note file name)}"""
    out = {}
    for n, (table, field, start) in FIELD.items():
        note = next((HERE / "docs" / "notes").glob(f"*-{n}.md"))
        line = next(x[2:] for x in note.read_text(encoding="utf-8").splitlines() if x.startswith(f"- {start}"))
        out[n] = (table, field, line, note.name)
    return out
