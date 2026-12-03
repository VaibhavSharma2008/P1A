import argparse,json
from .generator import generate_datasets
from .pipeline import process_csv

def main():
    p=argparse.ArgumentParser(description="P1A synthetic trade simulator")
    sub=p.add_subparsers(dest="cmd",required=True)
    g=sub.add_parser("generate"); g.add_argument("--output-dir",default="data/input"); g.add_argument("--manifest-dir",default="manifests")
    g.add_argument("--seed",type=int,default=20261128); g.add_argument("--sessions",type=int,default=80)
    g.add_argument("--min-trades",type=int,default=12); g.add_argument("--max-trades",type=int,default=19)
    q=sub.add_parser("process"); q.add_argument("csv_path"); q.add_argument("--output"); q.add_argument("--report")
    a=p.parse_args()
    if a.cmd=="generate":
        if a.sessions<1 or a.min_trades<1 or a.max_trades<a.min_trades: p.error("invalid generation range")
        print(json.dumps(generate_datasets(a.output_dir,a.manifest_dir,a.seed,a.sessions,(a.min_trades,a.max_trades)),indent=2))
    else:
        table,report=process_csv(a.csv_path,a.output,a.report)
        print(json.dumps({"rows":len(table),"quality_report":report.to_dict()},indent=2))
if __name__=="__main__": main()
