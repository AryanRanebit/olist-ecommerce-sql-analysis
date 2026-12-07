import sqlite3, pandas as pd, numpy as np, json
c=sqlite3.connect('data/processed/olist.db')
o=pd.read_sql("""select o.order_id,c.customer_unique_id cu,c.customer_state st,o.order_purchase_timestamp p,o.order_delivered_customer_date d,o.order_estimated_delivery_date e
 from orders o join customers c using(customer_id) where o.order_status='delivered' and o.order_delivered_customer_date is not null""",c)
it=pd.read_sql("""select i.order_id,i.price,i.freight_value,coalesce(t.product_category_name_english,'unknown') cat from order_items i left join products p using(product_id) left join category_translation t on t.product_category_name=p.product_category_name""",c)
agg=it.groupby('order_id').agg(rev=('price','sum'),fr=('freight_value','sum')).reset_index()
top=it.sort_values('price',ascending=False).drop_duplicates('order_id')[['order_id','cat']]
rs=pd.read_sql("select order_id,avg(review_score) rs from order_reviews group by order_id",c)
o=o.merge(agg,on='order_id',how='left').merge(top,on='order_id',how='left').merge(rs,on='order_id',how='left'); o['rev']=o.rev.fillna(0); o['fr']=o.fr.fillna(0); o['cat']=o.cat.fillna('unknown')
for k in 'pde': o[k]=pd.to_datetime(o[k])
o['m']=(o.p.dt.year-2016)*12+o.p.dt.month
o['dd']=((o.d-o.p).dt.total_seconds()/86400).round(1)
o['ld']=np.ceil(((o.d-o.e).dt.total_seconds()/86400)).astype(int)
print(len(o),o.rev.sum(),o.cu.nunique())
oc=o.groupby('cu').order_id.transform('count'); o['oc']=oc
sts=sorted(o.st.unique()); cats=sorted(o.cat.unique())
cu_idx={u:i for i,u in enumerate(o.cu.unique())}
D=dict(m=o.m.tolist(),s=[sts.index(x) for x in o.st],c=[cats.index(x) for x in o.cat],rev=o.rev.round(2).tolist(),fr=o.fr.round(2).tolist(),dd=o.dd.tolist(),ld=o.ld.tolist(),rs=[0 if pd.isna(x) else round(x,1) for x in o.rs],cu=[cu_idx[u] for u in o.cu],oc=o.oc.tolist(),ST=sts,CAT=cats)
# cohort
f=o.sort_values('p').groupby('cu').m.min().rename('f'); x=o[['cu','m']].drop_duplicates().merge(f,on='cu'); x['k']=x.m-x.f
sz=f.value_counts().sort_index(); rows=[];labels=[]
for fm in range(13,27):
    n=sz.get(fm,0); r=[round(100*x[(x.f==fm)&(x.k==k)].cu.nunique()/n,2) for k in range(1,7)]; rows.append(r); labels.append(fm)
D['coh']=dict(m=labels,n=[int(sz[m]) for m in labels],z=rows)
json.dump(D,open('data/processed/dashboard_data.json','w'),separators=(',',':'))
print(len(open('data/processed/dashboard_data.json').read())/1e6,'MB', D['coh']['z'][:2])
