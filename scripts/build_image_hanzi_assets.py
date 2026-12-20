"""Build image-to-translation table for game_body_jp textures, plus deduplicated Hanzi TSV + PNG glyph sheet
for Photoshop/image editing (including '信赖铃音 肖邦之梦' for title.bmd/textures/13.png).
"""
import csv
import json
import os
import sys
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

OUT_IMG = r"e:\Gemini\trustybell_analysis\output\images"
MAN_PATH = os.path.join(OUT_IMG, "matched_pairs_manifest.json")
CHARMAP_PATH = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
P1_PATH = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"
P1G_PATH = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"


def build_image_table():
    man = json.load(open(MAN_PATH, encoding="utf-8"))
    rows = []

    # 1. Title screen (explicitly requested by user: 信赖铃音 肖邦之梦)
    rows.append({
        "jp_image_path": "game_body_jp/title.bmd/textures/13.png",
        "mod_ref_image": "update_139_360/title.bmd/textures/13.png",
        "dim": "1024x512",
        "category": "主标题界面",
        "jp_text": "Trusty Bell トラスティベル ～ショパンの夢～ / NEW GAME / LOAD / OPTION",
        "target_zh_text": "信赖铃音 肖邦之梦 / NEW GAME / LOAD / OPTION",
        "notes": "按用户要求保留两组英文菜单",
    })

    # 2. Chapter & event title cards from unique_candidate_targets (cfdata/e*.e)
    chapter_map = {
        "cfdata/e1000.e": ("第一章 雨だれ", "第一章 雨滴"),
        "cfdata/e2000.e": ("第二章 革命", "第二章 革命"),
        "cfdata/e3000.e": ("第三章 幻想即興曲", "第三章 幻想即兴曲"),
        "cfdata/e4000.e": ("第四章 華麗なる大円舞曲", "第四章 华丽大圆舞曲"),
        "cfdata/e5000.e": ("第五章 夜想曲", "第五章 夜曲"),
        "cfdata/e6000.e": ("第六章 別れの曲", "第六章 离别曲"),
        "cfdata/e7000.e": ("第七章 英雄", "第七章 英雄"),
        "cfdata/e8000.e": ("最終章 鏡天花", "终章 镜天花"),
    }
    for t in man["unique_candidate_targets"]:
        c = t["jp_container"]
        if c == "title.bmd":
            continue
        mod_ref = t["sources"][0]["rel"] if t["sources"] else ""
        mod_dir = "update_139_ps3/" if t["sources"][0]["mod"] == "ps3" else "update_139_360/"
        if c in chapter_map:
            jp_t, zh_t = chapter_map[c]
            cat = "章节标题图"
            note = "竖版/横版按原图方向对齐，使用肖邦乐章标准译名"
        elif c.startswith("cfdata/e9"):
            jp_t = "ショパンの夢 / 歴史・回想字幕"
            zh_t = "肖邦之梦 回想字幕（参考对应PS3/360改图）"
            cat = "肖邦生平/回想字幕图"
            note = "可直接参考 mod_ref_image 对应中文排版"
        elif c.startswith("cfdata/"):
            jp_t = "剧情/地名/提示事件贴图"
            zh_t = "事件贴图（强音 华尔兹 小行板 保持音 渐慢镇 阿哥哥 巴洛克）"
            cat = "剧情事件贴图"
            note = "若含地名/势力名，务必按新版音乐术语表统一"
        else:
            jp_t = "系统UI贴图"
            zh_t = "系统界面贴图（存档 读档 设置 装备 道具 必杀技 攻击 防御 反击）"
            cat = "AppKeep系统UI"
            note = "注意核对原图与mod参考图用途是否一致"
        rows.append({
            "jp_image_path": t["jp_out_rel"],
            "mod_ref_image": f"{mod_dir}{mod_ref}",
            "dim": f"{t['jp_width']}x{t['jp_height']}",
            "category": cat,
            "jp_text": jp_t,
            "target_zh_text": zh_t,
            "notes": note,
        })

    from release_checks import AUDIT, load
    candidates = {r["jp_image_path"]: r for r in rows}
    labels = {228: "存档", 229: "读档", 305: "道具设定", 311: "道具栏",
              327: "雨滴 革命 夜曲 离别曲", 328: "幻想即兴曲 华丽大圆舞曲 英雄波兰舞曲 葬送进行曲",
              424: "跳过？ 是 否"}
    rows = []
    for entry in load(AUDIT / "finished_66_images_writeback_manifest.json")["entries"]:
        path = "game_body_jp/" + entry["png_rel"]
        if entry["container"] == "appkeep.bmd":
            w, h = entry["jp_size"]
            row = dict(jp_image_path=path, mod_ref_image="", dim=f"{w}x{h}", category="AppKeep",
                       jp_text="", target_zh_text=labels[entry["tex_index"]], notes="按成品清单定位")
        else:
            row = candidates[path]
        if not entry["changed"]:
            row["notes"] = "与原图一致，跳过重压缩"
        rows.append(row)

    csv_path = os.path.join(OUT_IMG, "image_text_translation_map.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["jp_image_path", "mod_ref_image", "dim", "category", "jp_text", "target_zh_text", "notes"])
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {csv_path} ({len(rows)} entries)")
    return rows


def build_hanzi_tsv_and_png(rows):
    # Collect all unique CJK Hanzi from target_zh_text + essential UI/character/location names for image editing
    extra_corpus = (
        "信赖铃音肖邦之梦新游戏读档设置"
        "序章第一章雨滴第二章革命第三章幻想即兴曲第四章华丽大圆舞曲第五章夜曲第六章离别曲第七章英雄波兰舞曲终章镜天花"
        "阿雷格雷托波尔卡毕特薇奥拉萨尔萨玛琪吉尔巴法尔塞托克拉维斯华尔兹莱加托克雷仙多瑟蕾娜德赋格图巴朗多索尔费日乔治桑"
        "强音巴洛克小行板行板镇保持音渐慢镇阿哥哥副歌平原延长记号要塞哈农之丘滑奏绝壁柔板湿原如歌旅店木鱼大瀑布慢板墓地海盗船柔美号"
        "升号大雪山哇音熔岩洞曼陀林教会钢片琴森林咏叹调神殿至尾声遗迹摇滚山牛铃平原大提琴之树哀歌木琴塔梦幻沙丘噪音尽头双簧塔齐奏"
        "存档读档装备道具配置编队调整队伍等级乐谱碎片敌人照片系统音乐音量震动日语英语确定取消返回"
        "攻击防御反击必杀技和声连携回响思考时间行动时间游戏结束战斗结算等级提升胜利败北合奏花封药矿封药花滴药"
    )
    freq = Counter()
    sources = {}
    for r in rows:
        for ch in r["target_zh_text"]:
            if 0x4E00 <= ord(ch) <= 0x9FFF:
                freq[ch] += 1
                sources.setdefault(ch, set()).add(r["category"])
    for ch in extra_corpus:
        if 0x4E00 <= ord(ch) <= 0x9FFF:
            freq[ch] += 1
            sources.setdefault(ch, set()).add("核心专名/UI")

    chars = sorted(freq.keys(), key=lambda c: (-freq[c], ord(c)))
    tsv_path = os.path.join(OUT_IMG, "image_hanzi_charset.tsv")
    with open(tsv_path, "w", encoding="utf-8-sig", newline="") as f:
        f.write("char\tunicode\tfreq\tsources\n")
        for ch in chars:
            f.write(f"{ch}\tU+{ord(ch):04X}\t{freq[ch]}\t{','.join(sorted(sources[ch]))}\n")
    print(f"Saved {tsv_path} ({len(chars)} unique Hanzi)")

    # Render PNG glyph sheet: use game's own p1.fnt (handwritten style) where available, fallback to STKAITI
    cm = json.load(open(CHARMAP_PATH, encoding="utf-8"))
    ch2code = {v: int(k, 16) for k, v in cm.items()}
    p1 = parse_font(P1_PATH)
    p1_g = parse_font(P1G_PATH)

    # Also check JP original p1.fnt for kanji that already exist in JP Shift-JIS
    f_kai = ImageFont.truetype(r"C:\Windows\Fonts\STKAITI.TTF", 42)
    lbl_font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 13)

    cols = 16
    cell_w, cell_h = 112, 72
    rows_n = (len(chars) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows_n * cell_h + 36), (18, 20, 26))
    dr = ImageDraw.Draw(sheet)
    dr.text((10, 8), f"Trusty Bell 图片修图用全量汉字字形表（共 {len(chars)} 字：左=p1.fnt手写风 / 右=p1_g.fnt黑体风，缺失槽位用楷体补全）", fill=(255, 225, 120), font=lbl_font)

    for idx, ch in enumerate(chars):
        gx = (idx % cols) * cell_w
        gy = 36 + (idx // cols) * cell_h
        code = ch2code.get(ch)
        if code is None:
            try:
                b = ch.encode("cp932")
                if len(b) == 2:
                    code = (b[0] << 8) | b[1]
            except Exception:
                code = None

        if code is not None and code in p1["mbc_glyphs"]:
            g1, _ = decode_glyph(p1["data"], p1["mbc_glyphs"][code])
            g2, _ = decode_glyph(p1_g["data"], p1_g["mbc_glyphs"][code])
            sheet.paste(g1.convert("RGB"), (gx + 4, gy + 20))
            sheet.paste(g2.convert("RGB"), (gx + 56, gy + 20))
            tag_col = (140, 255, 160)
        else:
            im = Image.new("L", (48, 48), 0)
            d2 = ImageDraw.Draw(im)
            bb = d2.textbbox((0, 0), ch, font=f_kai)
            d2.text(((48 - (bb[2] - bb[0])) // 2 - bb[0], (48 - (bb[3] - bb[1])) // 2 - bb[1]), ch, fill=255, font=f_kai)
            sheet.paste(im.convert("RGB"), (gx + 4, gy + 20))
            tag_col = (255, 180, 100)

        dr.text((gx + 4, gy + 2), f"{ch} U+{ord(ch):04X}", fill=tag_col, font=lbl_font)

    png_path = os.path.join(OUT_IMG, "image_hanzi_glyphs.png")
    sheet.save(png_path)
    print(f"Saved {png_path} ({sheet.size})")


def main():
    rows = build_image_table()
    build_hanzi_tsv_and_png(rows)


if __name__ == "__main__":
    main()
