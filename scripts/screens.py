"""specs/ 를 읽는다: 화면 목록(app/screens.md)과 기능 사양의 요구사항(FR).

화면 ID 와 식별자가 겹치면 다른 화면의 요소를 확인하고도 통과할 수 있어, 등록과 시작 전에 막는다.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "specs" / "app" / "screens.md"
NAME = "specs/app/screens.md"
FIELDS = ("화면", "들어가는 길", "구분되는 특징")
SCREEN = r"[a-z][A-Za-z0-9]*"
ELEMENT = r"[a-z][A-Za-z0-9]*(?:-(?:[A-Za-z0-9]+|<[A-Za-z0-9]+>))*"


def field(body, name):
    m = re.search(r"^- %s:[ \t]*(.*)$" % re.escape(name), body, re.M)
    return m.group(1).strip() if m else None


def load():
    """({화면 ID: {"text": 원문, "ids": [식별자]}}, [오류])"""
    if not FILE.is_file():
        return {}, ["%s 가 없습니다" % NAME]
    text = re.sub(r"<!--.*?-->", "", FILE.read_text(encoding="utf-8"), flags=re.S)
    screens, errors, lower, seen = {}, [], {}, {}
    for part in re.split(r"^(?=## )", text, flags=re.M)[1:]:
        name = part.splitlines()[0][3:].strip()
        if not re.fullmatch(SCREEN, name):
            errors.append("화면 ID '%s' 는 영문 소문자로 시작하고 영문과 숫자만 씁니다" % name)
            continue
        if name.lower() in lower:
            errors.append("화면 ID 가 겹칩니다: %s, %s" % (lower[name.lower()], name))
            continue
        lower[name.lower()] = name
        for f in FIELDS:
            value = field(part, f)
            if not value:
                errors.append("%s 의 '%s' 이(가) 비었습니다" % (name, f))
            elif f != "들어가는 길":
                if (f, value) in seen:
                    errors.append("%s 와 %s 의 '%s' 이(가) 같습니다(%s). 같은 화면이면 하나로 합치고, 다르면 구분되게 적으세요"
                                  % (seen[f, value], name, f, value))
                seen.setdefault((f, value), name)
        ids = []
        for row in re.findall(r"^\|(.+)\|[ \t]*$", part, re.M):
            cell = row.split("|")[0].strip()
            if cell == "식별자" or re.fullmatch(r":?-+:?", cell):
                continue
            i = cell.strip("`")
            if not re.fullmatch(re.escape(name) + ":" + ELEMENT, i):
                errors.append("%s 의 식별자 '%s' 는 '%s:요소' 형식이어야 합니다(요소는 영문 소문자로 시작)" % (name, i, name))
            elif i in ids:
                errors.append("식별자가 겹칩니다: %s" % i)
            else:
                ids.append(i)
        if not ids:
            errors.append("%s 에 식별자가 없습니다" % name)
        screens[name] = {"text": part.strip(), "ids": ids}
    return screens, errors


def used(body):
    """task 의 '화면' 칸. (화면 ID 목록, 오류). '없음' 이면 빈 목록."""
    value = field(body, "화면")
    if not value:
        return [], "'화면' 칸이 없습니다. specs/app/screens.md 의 화면 ID 나 '없음' 을 적으세요"
    if value == "없음":
        return [], None
    names = [x.strip().strip("`") for x in value.split(",")]
    bad = [x for x in names if not re.fullmatch(SCREEN, x)]
    if bad:
        return [], "'화면' 칸을 읽을 수 없습니다('%s'). 'aList, aDetail' 이나 '없음' 으로 적으세요" % value
    return list(dict.fromkeys(names)), None


def check_task(body, screens):
    """task 가 쓰는 화면과 식별자, 사양의 FR 이 실제로 있는지 본다."""
    names, error = used(body)
    errors = [error] if error else []
    errors += ["화면 '%s' 가 %s 에 없습니다" % (n, NAME) for n in names if n not in screens]
    for i in re.findall(r"`(%s:%s)`" % (SCREEN, ELEMENT), body):
        s = i.split(":")[0]
        if s in screens:
            if i not in screens[s]["ids"] and not any(fits(i, x) for x in screens[s]["ids"]):
                errors.append("식별자 `%s` 가 %s 에 없습니다" % (i, NAME))
            elif s not in names:
                errors.append("`%s` 를 쓰지만 '화면' 칸에 %s 가 없습니다" % (i, s))
    for path, fr, text in requirements(body):
        if text is None:
            errors.append("사양 %s%s 이(가) 없습니다" % (path, " 의 " + fr if fr else ""))
    return errors


def fits(i, pattern):
    """`aList:item-3` 은 `aList:item-<id>` 로 등록된 것이다."""
    return re.fullmatch(re.sub(r"<[^>]+>", "[A-Za-z0-9]+", pattern), i) is not None


def requirements(body):
    """'사양' 칸의 [(파일, FR 번호 또는 None, 본문 또는 None)]"""
    out = []
    for part in re.split(r"(?=specs/)", field(body, "사양") or "")[1:]:
        m = re.match(r"specs/[^\s`),]+\.md", part)
        if not m:
            continue
        path = m.group(0)
        text = (ROOT / path).read_text(encoding="utf-8") if (ROOT / path).is_file() else None
        for fr in re.findall(r"FR-\d+", part[m.end():]) or [None]:
            found = text
            if fr and text is not None:
                hit = re.search(r"^- \*\*%s\*\*.*(?:\n(?!- \*\*|#).*)*" % fr, text, re.M)
                found = hit.group(0) if hit else None
            out.append((path, fr, found))
    return out


def undecided(body):
    """사용자 확인이 남은 요구사항."""
    return ["%s %s" % (p, fr) for p, fr, text in requirements(body) if fr and text and "[확인 필요" in text]
