#!/usr/bin/env python3
"""Assemble values-ar strings.xml + nm_strings.xml from translated chunks.
Validates placeholder parity against the English source; reports mismatches.
"""
import json, re, sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "android/src/android/app/src/main/res"
WORK = ROOT / ".arabic-work"

PH = re.compile(r"%(?:\d+\$)?[dsf]|%%")

SPECIAL_AR = {
    "bg_service_sessions": [("zero", "لا جلسات"), ("one", "جلسة واحدة"), ("two", "جلستان"),
                            ("few", "%d جلسات"), ("many", "%d جلسة"), ("other", "%d جلسة")],
    "chat_delete_from_here_dialog_body": [
        ("zero", "الرسالة دي وكل اللي بعدها هيتمسح. مفيش رسايل. ومش هينفع ترجع في كده."),
        ("one", "الرسالة دي وكل اللي بعدها هيتمسح. رسالة واحدة في المجموع. ومش هينفع ترجع في كده."),
        ("two", "الرسالة دي وكل اللي بعدها هيتمسح. رسالتان في المجموع. ومش هينفع ترجع في كده."),
        ("few", "الرسالة دي وكل اللي بعدها هيتمسح. %d رسائل في المجموع. ومش هينفع ترجع في كده."),
        ("many", "الرسالة دي وكل اللي بعدها هيتمسح. %d رسالة في المجموع. ومش هينفع ترجع في كده."),
        ("other", "الرسالة دي وكل اللي بعدها هيتمسح. %d رسالة في المجموع. ومش هينفع ترجع في كده.")],
    "model_picker_show_models": [("zero", "إظهار النماذج"), ("one", "إظهار نموذج واحد"), ("two", "إظهار نموذجين"),
                                 ("few", "إظهار %d نماذج"), ("many", "إظهار %d نموذج"), ("other", "إظهار %d نموذج")],
    "model_picker_models_count": [("zero", "لا نماذج"), ("one", "نموذج واحد"), ("two", "نموذجان"),
                                  ("few", "%d نماذج"), ("many", "%d نموذج"), ("other", "%d نموذج")],
    "nm_star_tasks": [("zero", "لسه مفيش مهام خلصت. لو ونيس ساعدك، قول لحد عنه."),
                      ("one", "مهمة واحدة خلصت. لو ونيس ساعدك، قول لحد عنه."),
                      ("two", "مهمتان خلصتا. لو ونيس ساعدك، قول لحد عنه."),
                      ("few", "%1$d مهام خلصت. لو ونيس مفيد ليك، قول لحد عنه."),
                      ("many", "%1$d مهمة خلصت. لو ونيس مفيد ليك، قول لحد عنه."),
                      ("other", "%1$d مهمة خلصت. لو ونيس مفيد ليك، قول لحد عنه.")],
    "nm_star_days_used": [("zero", "يومك مع ونيس بيبدأ. لو ساعدك، قول لحد عنه."),
                          ("one", "يوم مع ونيس. لو ساعدك، قول لحد عنه."),
                          ("two", "يومان مع ونيس. لو ساعدك، قول لحد عنه."),
                          ("few", "%1$d أيام مع ونيس. لو بقى جزء من يومك، قول لحد عنه."),
                          ("many", "%1$d يوم مع ونيس. لو بقى جزء من يومك، قول لحد عنه."),
                          ("other", "%1$d يوم مع ونيس. لو بقى جزء من يومك، قول لحد عنه.")],
    "nm_goal_every_hours": [("zero", "بيفحص كل ساعة"), ("one", "بيفحص كل ساعة"), ("two", "بيفحص كل ساعتين"),
                            ("few", "بيفحص كل %d ساعات"), ("many", "بيفحص كل %d ساعة"), ("other", "بيفحص كل %d ساعة")],
    "nm_hub_service_devices": [("zero", "مفيش أجهزة متصلة"), ("one", "جهاز واحد متصل"), ("two", "جهازان متصلان"),
                               ("few", "%d أجهزة متصلة"), ("many", "%d جهاز متصل"), ("other", "%d جهاز متصل")],
}
ARRAYS_AR = {
    "nm_name_suggestions": ["ونيس", "نور", "سالم", "ليلى", "كريم", "هنا", "عمر", "ريم"],
    "nm_weekdays": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
}
OVERRIDES = {
    "app_name": "ونيس",
    "nm_cloud_title": "سحابة ونيس",
    "nm_cloud_server_hint": "https://relay.example.org",
}
_hard = WORK / "hardcoded-ar.json"
if _hard.is_file():
    OVERRIDES.update(json.loads(_hard.read_text(encoding="utf-8")))


def load_ar(tag):
    out = {}
    for p in sorted(WORK.glob(f"{tag}-*-ar.json")):
        out.update(json.loads(p.read_text(encoding="utf-8")))
    return out


def build(src_name, tag, out_name):
    src = ET.parse(RES / "values" / src_name).getroot()
    ar = load_ar(tag)
    ar.update(OVERRIDES)
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             "<!-- Wanees: Arabic translation (Slice 1). Every key mirrors values/" + src_name + ". -->",
             "<resources>"]
    missing, mismatch, kept_en = [], [], []
    n_src = 0
    for e in src:
        name = e.get("name")
        n_src += 1
        if e.tag == "plurals":
            items = SPECIAL_AR[name]
            lines.append(f'    <plurals name="{name}">')
            for q, txt in items:
                lines.append(f'        <item quantity="{q}">{escape(txt)}</item>')
            lines.append("    </plurals>")
            continue
        if e.tag == "string-array":
            lines.append(f'    <string-array name="{name}">')
            for txt in ARRAYS_AR[name]:
                lines.append(f"        <item>{escape(txt)}</item>")
            lines.append("    </string-array>")
            continue
        en = "".join(e.itertext())
        txt = ar.get(name)
        if txt is None:
            missing.append(name)
            txt = en
        if sorted(PH.findall(en)) != sorted(PH.findall(txt)):
            mismatch.append((name, PH.findall(en), PH.findall(txt)))
        if txt == en and re.search(r"[A-Za-z]{3,}", en):
            kept_en.append(name)
        attrs = "".join(f' {k}="{v}"' for k, v in e.attrib.items() if k != "name")
        # Android: a lone apostrophe must be escaped unless the value is quoted.
        safe = txt.replace("\\'", "'").replace("'", "\\'")
        lines.append(f'    <string name="{name}"{attrs}>{escape(safe)}</string>')
    lines.append("</resources>")
    out = RES / "values-ar" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ET.parse(out)  # must be well-formed
    print(f"{out_name}: source={n_src} missing={len(missing)} mismatch={len(mismatch)} kept_en={len(kept_en)}")
    if missing:
        print("  missing:", missing[:20])
    if mismatch:
        print("  mismatch:", mismatch[:20])
    print("  kept_en sample:", kept_en[:30])
    return n_src, missing, mismatch, kept_en


if __name__ == "__main__":
    total = build("strings.xml", "up", "strings.xml")
    total2 = build("nm_strings.xml", "nm", "nm_strings.xml")
    bad = total[1] + total2[1]
    mm = total[2] + total2[2]
    sys.exit(1 if (bad or mm) else 0)
