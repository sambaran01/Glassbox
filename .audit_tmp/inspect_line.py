from pathlib import Path
p=Path('data/accepted_2007_to_2018Q4.csv')
with p.open('rb') as f:
    for number, line in enumerate(f, start=1):
        if number in {421097, 421098, 421099}:
            print(number, repr(line[:150].decode('utf-8', errors='replace')))
        if number >= 421099:
            break
