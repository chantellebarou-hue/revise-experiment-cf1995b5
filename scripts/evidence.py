"""Resolve a local evidence index, hash files, check exact numeric/text anchors. Read-only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from contract import load


def pointer(obj, path):
    if path == "":
        return obj
    if not path.startswith("/"):
        raise ValueError("need JSON Pointer, e.g. /versions/v1/n")
    for part in path[1:].split("/"):
        key = part.replace("~1","/").replace("~0","~")
        if isinstance(obj,list):
            if not key.isascii() or not key.isdecimal() or str(int(key))!=key:
                raise ValueError("invalid array index")
            obj=obj[int(key)]
        elif isinstance(obj,dict):
            obj=obj[key]
        else:
            raise ValueError("pointer descends into scalar")
    return obj


def check(root, items):
    root=Path(root).resolve()
    cache, hashes, verified, errors, review = {}, {}, [], [], []
    if not isinstance(items,dict) or not items:
        raise ValueError("expected nonempty object keyed by unique evidence IDs")
    for code,item in items.items():
        try:
            rel = item["file"]
            if not code or not item.get("claim") or not rel:
                raise ValueError("missing ID/file/claim")
            file = (root/rel).resolve()
            if root not in file.parents or not file.is_file():
                raise ValueError("missing or outside input")
            if rel not in hashes:
                h=sha256()
                with file.open("rb") as f:
                    for block in iter(lambda:f.read(65536),b""):
                        h.update(block)
                hashes[rel]=h.hexdigest()
            if "sha256" in item and item["sha256"]!=hashes[rel]:
                raise ValueError("source changed")
            if "ptr" in item:
                key=(file,"json")
                if key not in cache:
                    cache[key]=load(file)
                actual=pointer(cache[key],item["ptr"])
                if actual!=item["value"] or isinstance(actual,bool)!=isinstance(item["value"],bool):
                    raise ValueError("value differs at "+item["ptr"])
            elif "lines" in item:
                key=(file,"text")
                if key not in cache:
                    cache[key]=file.read_text(encoding="utf-8-sig").splitlines()
                a,b=item["lines"]
                quote=item["quote"]
                if not 1<=a<=b<=len(cache[key]) or not quote.strip() or quote not in "\n".join(cache[key][a-1:b]):
                    raise ValueError("line anchor mismatch")
            elif item.get("locator"):
                review.append(code+": inspect "+str(item["locator"])+" against original")
                continue
            else:
                raise ValueError("missing locator")
            verified.append(code)
        except (ValueError, KeyError, IndexError, AttributeError, TypeError, OSError) as e:
            errors.append(f"{code}: {e}")
    return dict(sha256=hashes, matched=verified, errors=errors, manual=review)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory")
    p.add_argument("index")
    args=p.parse_args()
    result=check(args.directory,load(args.index))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(result["errors"])))
