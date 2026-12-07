import json,plotly.offline as po,pandas as pd
D=open('data/processed/dashboard_data.json').read()
R='results/'
sg=pd.read_csv(R+'segment_summary.csv'); rg=pd.read_csv(R+'repeat_purchase_gap.csv')
SEG=json.dumps([[r.segment,int(r.customers),r.customer_pct,r.revenue_pct] for r in sg.itertuples()])
GAP=json.dumps([[r.gap_bucket,int(r.repeat_customers),r.pct_of_repeat_customers] for r in rg.itertuples()])
t=open('src/dashboard/tpl.html').read().replace('/*PLOTLY*/',po.get_plotlyjs()).replace('/*DATA*/',D).replace('/*SEG*/',SEG).replace('/*GAP*/',GAP)
open('docs/dashboard/olist_dashboard.html','w').write(t); print(len(t)/1e6)
