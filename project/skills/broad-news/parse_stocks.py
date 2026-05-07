import json
import sys
import os

def parse_and_append():
    lines = sys.stdin.readlines()
    stocks = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("SYMBOL"):
            continue
        parts = line.split(None, 1)
        if len(parts) >= 2:
            symbol = parts[0].strip()
            name = parts[1].strip()
            stocks.append({"symbol": symbol, "name": name})
    
    target = "/home/vishmitha/skilldemo/project/skills/broad-news/master_stock_list.json"
    existing = []
    if os.path.exists(target):
        try:
            with open(target, 'r') as f:
                existing = json.load(f)
        except:
            pass
    
    # Merge and dedup
    seen = {s['symbol'] for s in existing}
    for s in stocks:
        if s['symbol'] not in seen:
            existing.append(s)
            seen.add(s['symbol'])
            
    with open(target, 'w') as f:
        json.dump(existing, f, indent=2)
    print(f"Updated {target}. Current total: {len(existing)}")

if __name__ == "__main__":
    parse_and_append()
