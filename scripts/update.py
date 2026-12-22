# runs everything: python scripts/update.py
import collect
import score
import readme

if __name__ == "__main__":
    collect.main()
    score.main()
    readme.main()
