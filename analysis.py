from __future__ import annotations
import json, math
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'zippto_data'
OUT = Path(__file__).resolve().parent
LAUNCH = pd.Timestamp('2026-09-28', tz='Asia/Kolkata')
COST = json.loads((DATA / 'cost_sheet.json').read_text(encoding='utf-8'))


def welch(a, b):
    a = np.asarray(a, dtype=float); b = np.asarray(b, dtype=float)
    diff = float(a.mean() - b.mean())
    va, vb = a.var(ddof=1), b.var(ddof=1)
    se2 = va / len(a) + vb / len(b)
    df = se2 ** 2 / ((va / len(a)) ** 2 / (len(a)-1) + (vb / len(b)) ** 2 / (len(b)-1))
    se = math.sqrt(se2); crit = stats.t.ppf(.975, df)
    p = stats.ttest_ind(a, b, equal_var=False).pvalue
    return {'difference': diff, 'ci95': [diff-crit*se, diff+crit*se], 'p': float(p)}


def main():
    orders_raw = pd.read_csv(DATA / 'orders.csv')
    raw_exact_dupes = int(orders_raw.duplicated().sum())
    raw_city_values = orders_raw.city.copy()
    stores = pd.read_csv(DATA / 'stores.csv')
    cust = pd.read_csv(DATA / 'customers.csv')
    assignment = pd.read_csv(DATA / 'experiment_assignment.csv')
    rider_cost = pd.read_csv(DATA / 'cost_rider_by_hour.csv').set_index('hour').rider_cost_per_order
    raw_ts = orders_raw.created_at.astype(str)
    raw_city_mismatch = int((orders_raw.city.astype(str) != orders_raw.store_id.map(stores.set_index('store_id').city)).sum())
    unmapped_store_rows = int(orders_raw.store_id.map(stores.set_index('store_id').city).isna().sum())
    is_utc = raw_ts.str.endswith('Z')
    ts = pd.Series(pd.NaT, index=orders_raw.index, dtype='datetime64[ns, Asia/Kolkata]')
    ts.loc[is_utc] = pd.to_datetime(raw_ts[is_utc], format='mixed', utc=True).dt.tz_convert('Asia/Kolkata').array
    ts.loc[~is_utc] = pd.to_datetime(raw_ts[~is_utc], format='%Y-%m-%d %H:%M:%S').dt.tz_localize('Asia/Kolkata').array
    orders_raw['created_ist'] = ts
    store_city = stores.set_index('store_id').city
    orders_raw['city'] = orders_raw.store_id.map(store_city)
    if orders_raw.city.isna().any():
        raise ValueError('Store-to-city mapping has unmatched rows')

    raw_n = len(orders_raw)
    exact_dupes = raw_exact_dupes
    duplicate_rows = int(orders_raw.order_id.duplicated().sum())
    repeated = orders_raw.groupby('order_id').size()
    assert repeated.max() == 2 and int((repeated > 1).sum()) == duplicate_rows
    duplicate_groups = orders_raw[orders_raw.order_id.duplicated(False)].groupby('order_id')
    assert duplicate_groups.status.nunique().max() == 1
    # The repeated IDs are duplicated order events; normalized timestamps and store IDs resolve alias differences.
    orders = orders_raw.sort_values(['order_id', 'source_system']).drop_duplicates('order_id', keep='last').copy()
    dedup_n = len(orders)
    dedup_city_mismatch = int((raw_city_values.loc[orders.index] != orders.store_id.map(store_city)).sum())
    tests = orders[orders.is_test].copy()
    test_n = len(tests)
    clean_rows = orders[~orders.is_test].copy()
    refunds = clean_rows[clean_rows.status.eq('REFUNDED')].copy()
    refunds['parent_order_id'] = refunds.order_id.str.removesuffix('-R')
    delivered = clean_rows[clean_rows.status.eq('DELIVERED')].copy()
    cancelled = clean_rows[clean_rows.status.eq('CANCELLED')].copy()
    assert refunds.parent_order_id.isin(set(delivered.order_id)).all()
    refund_by_parent = refunds.groupby('parent_order_id').gmv.sum()
    delivered['refund_gmv'] = delivered.order_id.map(refund_by_parent).fillna(0.0)
    delivered['night'] = delivered.created_ist.dt.hour.lt(4)
    delivered['hour'] = delivered.created_ist.dt.hour
    delivered['week'] = ((delivered.created_ist.dt.normalize() - LAUNCH.normalize()).dt.days // 7 + 1)
    delivered['revenue'] = .22 * (delivered.gmv - delivered.discount) + delivered.delivery_fee
    delivered['rider_cost'] = delivered.hour.map(rider_cost)
    delivered['packaging_cost'] = float(COST['packaging_cost_per_order_inr']) if 'packaging_cost_per_order_inr' in COST else float(COST['packaging_cost_per_order'])
    since = delivered[delivered.created_ist.ge(LAUNCH)].copy()
    assert since.week.between(1, 8).all()
    end_date = pd.Timestamp('2026-11-22')
    night_dates = pd.date_range(LAUNCH.tz_localize(None).normalize(), end_date, freq='D')
    enabled = stores[stores.night_enabled.astype(str).str.lower().eq('true')].copy()
    enabled_by_city = enabled.groupby('city').size()
    per_store_night = float(COST['night_store_cost_per_store_per_night_inr'])
    fixed_by_city = enabled_by_city * len(night_dates) * per_store_night
    fixed_total = float(fixed_by_city.sum())
    night = since[since.night].copy()
    day = since[~since.night].copy()
    city_night_orders = night.groupby('city').size()
    # Allocate each city-week's full fixed cost across that week's night orders, including empty store-nights.
    city_week_orders = night.groupby(['city','week']).size()
    weekly_fixed_by_city = (enabled_by_city * 7 * per_store_night).to_dict()
    city_week_fixed_per_order = {(city,int(week)):float(weekly_fixed_by_city[city]/count) for (city,week),count in city_week_orders.items()}
    since['store_cost_alloc'] = 0.0
    night_idx = since.index[since.night]
    night_keys = pd.MultiIndex.from_frame(since.loc[night_idx,['city','week']])
    since.loc[night_idx,'store_cost_alloc'] = [city_week_fixed_per_order[(city,int(week))] for city,week in night_keys]
    assert abs(float(since.store_cost_alloc.sum()) - fixed_total) < 0.01
    since['variable_margin'] = since.revenue - since.rider_cost - since.packaging_cost
    since['contribution_margin'] = since.variable_margin - since.store_cost_alloc
    night = since[since.night].copy(); day = since[~since.night].copy()

    # The 12 answers.
    city_net_gmv = (since.groupby('city').gmv.sum() + since.groupby('city').refund_gmv.sum()).sort_values(ascending=False)
    night_user_counts = night.groupby('customer_id').size()
    answer_values = {
      '1': f'{len(delivered):,}',
      '2': city_net_gmv.to_dict(),
      '3': 100 * len(night) / len(since),
      '4': {'night': night.gmv.mean(), 'day': day.gmv.mean()},
      '5': {'night': 100 * night.delivered_minutes.le(night.promised_minutes).mean(), 'day': 100 * day.delivered_minutes.le(day.promised_minutes).mean()},
      '6': {'night': (night.variable_margin.sum()-fixed_total)/len(night), 'day': day.variable_margin.mean()},
      '7': min(((g.variable_margin.sum()-fixed_by_city.get(city,0))/len(g), city) for city,g in night.groupby('city')),
      '8': {'repeat_users': int((night_user_counts >= 2).sum()), 'night_users': int(len(night_user_counts)), 'pct': 100 * (night_user_counts >= 2).mean()},
      '9': {'night': 100 * -night.refund_gmv.sum()/night.gmv.sum(), 'day': 100 * -day.refund_gmv.sum()/day.gmv.sum()},
      '10': duplicate_rows,
      '11': int(is_utc.sum()),
    }

    # City x hour-band contribution build, including all 4 enabled stores/city for all 56 nights.
    economics = []
    for city in sorted(since.city.unique()):
        for band, frame in [('Night', night[night.city.eq(city)]), ('Day', day[day.city.eq(city)])]:
            fixed = float(fixed_by_city.get(city, 0)) if band == 'Night' else 0.0
            revenue = float(frame.revenue.sum()); rider = float(frame.rider_cost.sum()); pack = float(frame.packaging_cost.sum())
            gm = float(frame.gmv.sum()); discount = float(frame.discount.sum()); fee = float(frame.delivery_fee.sum())
            cm = (revenue - rider - pack - fixed) / len(frame)
            economics.append({'city':city,'band':band,'orders':len(frame),'gmv':gm,'discounts':discount,'delivery_fees':fee,'net_revenue':revenue,'rider_cost':rider,'packaging_cost':pack,'night_store_cost':fixed,'cm_per_order':cm})

    # Assigned-user ITT experiment, keeping all assigned users (including zero-order users).
    users = assignment.merge(cust[['customer_id','city']], on='customer_id', how='left').set_index('customer_id')
    pre = delivered[delivered.created_ist.lt(LAUNCH)].groupby('customer_id').agg(pre_orders=('order_id','size'), pre_gmv=('gmv','sum'))
    users = users.join(pre).fillna({'pre_orders':0,'pre_gmv':0})
    post = since.groupby('customer_id').agg(orders=('order_id','size'),night_orders=('night','sum'),gmv=('gmv','sum'),night_gmv=('gmv',lambda x:x[since.loc[x.index,'night']].sum()))
    users = users.join(post).fillna({'orders':0,'night_orders':0,'gmv':0,'night_gmv':0})
    users['converted'] = (users.orders > 0).astype(int)
    users['night_converted'] = (users.night_orders > 0).astype(int)
    user_margin = since.groupby('customer_id').contribution_margin.sum()
    night_user_margin = night.groupby('customer_id').contribution_margin.sum()
    users = users.join(user_margin.rename('margin')).join(night_user_margin.rename('night_margin')).fillna({'margin':0,'night_margin':0})
    group_summary = {}
    for group, g in users.groupby('experiment_group'):
        ng = night[night.customer_id.isin(g.index)]
        group_summary[group] = {
          'assigned_users':len(g),'night_orders':int(g.night_orders.sum()),'night_orders_per_user':float(g.night_orders.mean()),
          'night_conversion_pct':100*float(g.night_converted.mean()),'conversion_pct':100*float(g.converted.mean()),
          'all_orders_per_user':float(g.orders.mean()),'aov_all':float(g.gmv.sum()/g.orders.sum()),
          'aov_night':float(g.night_gmv.sum()/g.night_orders.sum()),'night_margin_per_user':float(g.night_margin.mean()),
          'night_margin_per_order':float(ng.contribution_margin.mean()),'margin_per_user':float(g.margin.mean()),
        }
    free = users[users.experiment_group.eq('free_delivery')]
    control = users[users.experiment_group.eq('control')]
    exp_tests = {name:welch(free[a],control[b]) for name,a,b in [
      ('conversion','converted','converted'),('night_conversion','night_converted','night_converted'),
      ('all_order_frequency','orders','orders'),('night_orders_per_user','night_orders','night_orders'),
      ('margin_per_user','margin','margin'),('night_margin_per_user','night_margin','night_margin'),('pre_orders','pre_orders','pre_orders'),('pre_gmv','pre_gmv','pre_gmv') ]}
    # User-cluster bootstrap for order-weighted AOV (ratio of group sums).
    rng=np.random.default_rng(20261225)
    def ratio_boot(xgmv,xn,ygmv,yn,B=1500):
        xgmv=np.asarray(xgmv,float); xn=np.asarray(xn,float); ygmv=np.asarray(ygmv,float); yn=np.asarray(yn,float); vals=[]
        for start in range(0,B,75):
            m=min(75,B-start); ix=rng.integers(0,len(xn),(m,len(xn))); iy=rng.integers(0,len(yn),(m,len(yn)))
            vals.extend((xgmv[ix].sum(axis=1)/np.maximum(xn[ix].sum(axis=1),1)-ygmv[iy].sum(axis=1)/np.maximum(yn[iy].sum(axis=1),1)).tolist())
        arr=np.asarray(vals); return {'difference':float(xgmv.sum()/xn.sum()-ygmv.sum()/yn.sum()),'ci95':[float(np.quantile(arr,.025)),float(np.quantile(arr,.975))],'p':float(2*min(np.mean(arr<=0),np.mean(arr>=0)))} 
    exp_tests['all_aov']=ratio_boot(free.gmv,free.orders,control.gmv,control.orders)
    exp_tests['night_aov']=ratio_boot(free.night_gmv,free.night_orders,control.night_gmv,control.night_orders)
    city_balance = pd.crosstab(users.city, users.experiment_group)
    city_chi = stats.chi2_contingency(city_balance)
    exp_tests['city_balance_p'] = float(city_chi.pvalue)
    lift = group_summary['free_delivery']['night_orders_per_user']/group_summary['control']['night_orders_per_user']-1
    answer_values['12'] = {'free_delivery':group_summary['free_delivery']['night_orders_per_user'],'control':group_summary['control']['night_orders_per_user'],'lift_pct':100*lift}

    weekly = since[since.night].groupby('week').size().reindex(range(1,9),fill_value=0)
    wk_user = since[since.night].groupby(['customer_id','week']).size().unstack(fill_value=0).reindex(columns=range(1,9),fill_value=0).reindex(users.index,fill_value=0)
    wk_user['group'] = users.experiment_group
    week_rates = {}
    for week in range(1,9):
        week_rates[str(week)] = {}
        for group in ['free_delivery','control']:
            ids = users.index[users.experiment_group.eq(group)]
            week_rates[str(week)][group] = float(wk_user.loc[ids,week].mean())
    early = wk_user[[1,2]].mean(axis=1); late = wk_user[[7,8]].mean(axis=1)
    novelty = welch((late-early)[users.experiment_group.eq('free_delivery')],(late-early)[users.experiment_group.eq('control')])
    # Bonus: a descriptive, non-causal comparison of day frequency by night-user status.
    day_orders_user = day.groupby('customer_id').size().reindex(users.index,fill_value=0)
    night_buyer = users.index.isin(set(night.customer_id))
    bonus_day = {'night_users_day_orders_per_user':float(day_orders_user[night_buyer].mean()),'other_users_day_orders_per_user':float(day_orders_user[~night_buyer].mean()),'night_users':int(night_buyer.sum()),'other_users':int((~night_buyer).sum())}

    # Simple 4-week linear trend forecast; weekly counts and prediction intervals are shown as planning ranges.
    x = np.arange(1,9,dtype=float); y = weekly.to_numpy(dtype=float)
    slope, intercept, *_ = stats.linregress(x,y)
    residual_sd = float(np.sqrt(np.sum((y-(intercept+slope*x))**2)/(len(x)-2)))
    forecast=[]; tcrit=stats.t.ppf(.975,len(x)-2)
    for w in range(9,13):
        pred=intercept+slope*w; se=residual_sd*math.sqrt(1+1/len(x)+(w-x.mean())**2/np.sum((x-x.mean())**2))
        forecast.append({'week':w,'orders':round(max(0,pred)),'lo95':round(max(0,pred-tcrit*se)),'hi95':round(pred+tcrit*se)})

    quality = {
      'raw_rows':raw_n,'duplicate_rows_removed':duplicate_rows,'exact_duplicate_rows':exact_dupes,
      'non_exact_duplicate_rows':duplicate_rows-exact_dupes,'rows_after_dedup':dedup_n,
      'raw_alias_rows':raw_city_mismatch,'alias_rows_after_dedup':dedup_city_mismatch,
      'unmapped_store_rows':unmapped_store_rows,'raw_utc_rows':int(is_utc.sum()),
      'rows_after_timezone_normalization':raw_n,'raw_tests':int(orders_raw.is_test.sum()),'unique_test_rows_removed':test_n,
      'raw_status':orders_raw.status.value_counts().to_dict(),'dedup_status':orders.status.value_counts().to_dict(),
      'clean_status':clean_rows.status.value_counts().to_dict(),'refund_rows_raw':int(orders_raw.status.eq('REFUNDED').sum()),
      'refund_rows_after_dedup':len(refunds),'refund_rows_matched_to_delivered':int(refunds.parent_order_id.isin(set(delivered.order_id)).sum()),
      'test_delivered_raw':int((orders_raw.is_test & orders_raw.status.eq('DELIVERED')).sum()),
      'test_delivered_unique':int((tests.status.eq('DELIVERED')).sum()),'delivered_clean':len(delivered),
      'launch_orders':len(since),'launch_night_orders':len(night),'launch_day_orders':len(day),
      'enabled_stores':len(enabled),'enabled_stores_by_city':enabled_by_city.to_dict(),'nights':len(night_dates),'fixed_cost_total':fixed_total,
    }

    # Filter-ready public dashboard aggregates. No customer identifiers are exported.
    cities=['All']+sorted(since.city.unique().tolist()); bands=['All','Night','Day']; weeks=['All']+list(range(1,9)); groups=['All','free_delivery','control']
    dashboard={}
    for city in cities:
      for band in bands:
       for week in weeks:
        for group in groups:
         mask=pd.Series(True,index=since.index)
         if city!='All': mask &= since.city.eq(city)
         if band!='All': mask &= since.night.eq(band=='Night')
         if week!='All': mask &= since.week.eq(week)
         if group!='All': mask &= since.customer_id.map(users.experiment_group).eq(group)
         sub=since.loc[mask]
         counts=sub.groupby('customer_id').size()
         key='|'.join(map(str,(city,band,week,group)))
         dashboard[key]={'orders':int(len(sub)),'gmv':float(sub.gmv.sum()),'net_gmv':float((sub.gmv+sub.refund_gmv).sum()),
           'margin':float(sub.contribution_margin.sum()),'on_time':int(sub.delivered_minutes.le(sub.promised_minutes).sum()),
           'customers':int(len(counts)),'repeat_customers':int((counts>=2).sum()),'night_orders':int(sub.night.sum())}
    # Weekly city/band/group drill-down cells for chart/table.
    cells=[]
    grouped=since.groupby(['city','night','week',since.customer_id.map(users.experiment_group)],dropna=False)
    for (city,isnight,week,group),frame in grouped:
        cells.append({'city':city,'band':'Night' if isnight else 'Day','week':int(week),'group':group,'orders':int(len(frame)),
          'gmv':float(frame.gmv.sum()),'net_gmv':float((frame.gmv+frame.refund_gmv).sum()),'margin':float(frame.contribution_margin.sum()),
          'on_time':int(frame.delivered_minutes.le(frame.promised_minutes).sum())})
    payload={'filters':{'cities':cities,'bands':bands,'weeks':weeks,'groups':groups},'metrics':dashboard,'cells':cells,'weekly_night_orders':{str(k):int(v) for k,v in weekly.items()}}
    (OUT/'dashboard_data.js').write_text('window.ZIPPTODATA='+json.dumps(payload,separators=(',',':'))+';\n',encoding='utf-8')

    # Local DuckDB staging files for queries.sql; .gitignore keeps IDs and row-level data out of the public repo.
    stage_cols=['order_id','customer_id','city','created_ist','gmv','refund_gmv','discount','delivery_fee','promised_minutes','delivered_minutes','night','hour','week','revenue','rider_cost','packaging_cost','store_cost_alloc','contribution_margin']
    since[stage_cols].to_csv(OUT/'clean_delivered.csv',index=False)
    refunds[['parent_order_id','gmv']].rename(columns={'gmv':'refund_gmv'}).to_csv(OUT/'clean_refunds.csv',index=False)

    results={'quality':quality,'answers':answer_values,'economics':economics,'experiment':{'group_summary':group_summary,'tests':exp_tests,'weekly_night_rate':week_rates,'novelty_late_minus_early':novelty,'city_balance_table':city_balance.to_dict()},'bonus_day_orders':bonus_day,'forecast':forecast,'weekly_night_orders':{str(k):int(v) for k,v in weekly.items()}}
    (OUT/'results.json').write_text(json.dumps(results,indent=2,default=lambda x:float(x)),encoding='utf-8')
    print(json.dumps(results,indent=2,default=lambda x:float(x)))

if __name__=='__main__':
    main()




