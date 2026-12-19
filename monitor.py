#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
公众号/媒体官网 日更监控
抓取各市场化媒体的官网新闻列表，与本地 state.json 记录比对，
只把"新出现"的稿件（标题+链接）汇总成一封邮件发给你。

用法：
  python monitor.py                # 抓取并发送（如有更新）
  python monitor.py --dry-run      # 只抓取比对，打印结果，不发邮件
  python monitor.py --reset        # 清空基线（把当前所有稿件记为已见，不发邮件）

依赖：仅标准库 + lxml（lxml 已安装）。无需 requests/bs4。
"""

import json
import os
import re
import ssl
import sys
import smtplib
import argparse
import urllib.request
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formataddr

try:
    from lxml import html as LH
except ImportError:
    LH = None

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx()) as r:
        return r.read().decode("utf-8", "ignore")


def clean(txt):
    return re.sub(r"\s+", " ", (txt or "")).strip()


def parse_links(html_text, base_url, link_regex, prefix=""):
    """从 HTML 提取 (标题, 绝对链接)。优先用 lxml，失败则用正则兜底。"""
    base_host = re.match(r"(https?://[^/]+)", base_url)
    base_host = base_host.group(1) if base_host else ""
    rx = re.compile(link_regex)
    out = []

    if LH is not None:
        try:
            doc = LH.fromstring(html_text)
            for a in doc.xpath("//a"):
                href = a.get("href") or ""
                title = clean("".join(a.xpath(".//text()")))
                if not rx.search(href):
                    continue
                if href.startswith("//"):
                    href = "https:" + href
                if href.startswith("/"):
                    href = base_host + href
                elif not href.startswith("http"):
                    continue
                out.append((title, href))
            return out
        except Exception:
            pass

    for href, raw in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html_text, re.S):
        title = clean(re.sub(r"<[^>]+>", "", raw))
        if not rx.search(href):
            continue
        if href.startswith("//"):
            href = "https:" + href
        if href.startswith("/"):
            href = base_host + href
        elif not href.startswith("http"):
            continue
        out.append((title, href))
    return out


def normalize_url(u):
    """去掉 query / fragment，便于跨次比对去重。"""
    return re.sub(r"[?#].*$", "", u)


def collect(cfg):
    """抓取所有源，返回 {源名: [(标题,链接), ...]}"""
    result = {}
    flt = cfg.get("filter", {})
    min_len = flt.get("min_title_len", 9)
    max_len = flt.get("max_title_len", 80)
    excludes = flt.get("exclude_words", [])
    ex_rx = re.compile(flt.get("exclude_regex", r"^\s*$"))

    for src in cfg["sources"]:
        name, url = src["name"], src["url"]
        limit = src.get("limit", 15)
        try:
            html_text = fetch(url, cfg.get("request_timeout", 20))
            items = parse_links(html_text, url, src["link_regex"], src.get("prefix", ""))
        except Exception as e:
            result[name] = {"error": f"{type(e).__name__}: {e}", "items": []}
            print(f"  [ERR] {name}: {type(e).__name__}: {e}")
            continue

        seen, cleaned = set(), []
        for title, link in items:
            if not (min_len <= len(title) <= max_len):
                continue
            if any(w and w in title for w in excludes):
                continue
            if ex_rx.search(title):
                continue
            key = normalize_url(link)
            if key in seen:
                continue
            seen.add(key)
            cleaned.append({"title": title, "url": link})
            if len(cleaned) >= limit:
                break

        result[name] = {"error": None, "items": cleaned}
        print(f"  [OK]  {name}: 抓到 {len(cleaned)} 条")
    return result


def load_state(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_state(path, state):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def diff_and_update(cfg, current, state):
    """返回 {源名: [新增条目]}，并更新 state（保留最近 N 条 URL）。"""
    keep = 400
    new_items = {}
    for name, data in current.items():
        if data.get("error"):
            continue
        seen_urls = set(state.get(name, {}).get("urls", []))
        added = [it for it in data["items"] if normalize_url(it["url"]) not in seen_urls]
        if added:
            new_items[name] = added
        # 更新状态：本次抓到的全部 URL 并入，并保留最近 keep 条
        all_urls = [normalize_url(it["url"]) for it in data["items"]]
        merged = all_urls + [u for u in state.get(name, {}).get("urls", []) if u not in all_urls]
        state[name] = {
            "urls": merged[:keep],
            "last_check": datetime.now().isoformat(timespec="seconds"),
        }
    return new_items


def build_email(cfg, new_items, source_stats):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    total = sum(len(v) for v in new_items.values())

    m = MIMEMultipart("alternative")
    m["Subject"] = Header(f"【媒体更新】{now} 共 {total} 条新稿", "utf-8")
    sender = cfg["smtp"].get("user", "")
    m["From"] = formataddr((str(Header(cfg["smtp"].get("from_name", "媒体日更监控"), "utf-8")), sender))
    m["To"] = ", ".join(cfg["smtp"]["to"])

    plain_lines = [f"媒体更新扫描 {now}", f"共 {total} 条新稿", ""]
    html_rows = []
    for name, items in new_items.items():
        plain_lines.append(f"■ {name}（{len(items)} 条）")
        html_rows.append(
            f'<h3 style="margin:18px 0 8px;font-size:15px;color:#185FA5;'
            f'border-left:3px solid #185FA5;padding-left:8px;">{name}'
            f'<span style="color:#888;font-weight:400;font-size:13px;">（{len(items)} 条）</span></h3><ul>'
        )
        for it in items:
            plain_lines.append(f"  · {it['title']}\n    {it['url']}")
            html_rows.append(
                f'<li style="margin:6px 0;line-height:1.6;">'
                f'<a href="{it["url"]}" style="color:#1a1a1a;text-decoration:none;">{it["title"]}</a>'
                f'<br><a href="{it["url"]}" style="color:#576b95;font-size:12px;">{it["url"]}</a></li>'
            )
        html_rows.append("</ul>")

    plain_lines.append("")
    plain_lines.append("—— 各源状态 ——")
    for name, st in source_stats.items():
        plain_lines.append(f"  {name}: {st}")

    plain = "\n".join(plain_lines)
    html = (
        '<div style="font-family:-apple-system,\'PingFang SC\',sans-serif;'
        'max-width:680px;color:#1a1a1a;">'
        f'<p style="font-size:13px;color:#888;">扫描时间 {now}，共 '
        f'<b style="color:#185FA5;">{total}</b> 条新稿</p>'
        + "".join(html_rows)
        + '<p style="font-size:12px;color:#999;margin-top:24px;">—— 各源状态 ——<br>'
        + "<br>".join(f"{k}: {v}" for k, v in source_stats.items())
        + "</p></div>"
    )

    m.attach(MIMEText(plain, "plain", "utf-8"))
    m.attach(MIMEText(html, "html", "utf-8"))
    return m


def send_mail(cfg, msg):
    sc = cfg["smtp"]
    if not sc.get("enabled"):
        print("[邮件] smtp.enabled = false，跳过发送。")
        return False
    try:
        if sc.get("use_ssl", True):
            server = smtplib.SMTP_SSL(sc["host"], sc["port"], timeout=30, context=ssl_ctx())
        else:
            server = smtplib.SMTP(sc["host"], sc["port"], timeout=30)
            server.starttls(context=ssl_ctx())
        server.login(sc["user"], sc["password"])
        server.sendmail(sc["user"], [e["email"] if isinstance(e, dict) else e for e in sc["to"]], msg.as_string())
        server.quit()
        print(f"[邮件] 已发送给: {sc['to']}")
        return True
    except Exception as e:
        print(f"[邮件] 发送失败: {type(e).__name__}: {e}")
        return False


def main():
    ap = argparse.ArgumentParser(description="媒体日更监控")
    ap.add_argument("--dry-run", action="store_true", help="只抓取比对，不发邮件、不写状态")
    ap.add_argument("--reset", action="store_true", help="把当前所有稿件记为已见（重建基线）")
    ap.add_argument("--json-out", metavar="FILE", default="",
                    help="把新增结果写入 JSON 文件（供外部发信流程读取），并更新基线")
    ap.add_argument("--snapshot", metavar="FILE", default="",
                    help="把当前各源最新稿件快照写入 JSON 文件（用于首发订阅邮件），不改基线")
    args = ap.parse_args()

    cfg = load_config()
    state_path = os.path.join(HERE, cfg.get("state_file", "state.json"))

    print("=" * 52)
    print(f"开始抓取 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    current = collect(cfg)

    if args.reset:
        state = load_state(state_path)
        diff_and_update(cfg, current, state)
        save_state(state_path, state)
        print("[reset] 已把当前稿件记为基线，下次只推送更新的内容。")
        return

    if args.snapshot:
        snapshot = {
            name: data["items"] for name, data in current.items() if not data.get("error")
        }
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "sources_total": len(snapshot),
            "snapshot": snapshot,
        }
        with open(args.snapshot, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        total_snap = sum(len(v) for v in snapshot.values())
        print(f"[snapshot] 已写出 {args.snapshot}，共 {len(snapshot)} 个源 / {total_snap} 条稿件。")
        return

    state = load_state(state_path)
    new_items = diff_and_update(cfg, current, state)

    stats = {}
    for name, data in current.items():
        stats[name] = data["error"] if data.get("error") else f"{len(data['items'])} 条"

    total = sum(len(v) for v in new_items.values())
    print(f"\n新增稿件合计: {total} 条")

    if args.dry_run:
        print("[dry-run] 不发送邮件、不写入状态。")
        for name, items in new_items.items():
            print(f"\n■ {name} ({len(items)})")
            for it in items:
                print(f"   {it['title']}\n   {it['url']}")
        return

    if args.json_out:
        # 供外部（如智能体邮箱）发信流程读取：写结果文件 + 更新基线
        save_state(state_path, state)
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total": total,
            "new_items": new_items,
            "source_stats": stats,
        }
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[json-out] 已写出 {args.json_out}（新增 {total} 条），基线已更新。")
        return

    if total > 0:
        save_state(state_path, state)  # 有更新时才落盘
        msg = build_email(cfg, new_items, stats)
        send_mail(cfg, msg)
    else:
        save_state(state_path, state)
        print("[邮件] 无新增，本次不发信。")


if __name__ == "__main__":
    main()
