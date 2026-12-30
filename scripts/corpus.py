"""Deterministic synthetic events. Expected outputs are written by hand, independently of the plans."""
import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "work" / "data"
EXAMPLES = BASE / "examples"
COUNTS = dict(salesforce=1024, order=1024, source=1024, target=1024)
NAMES = ['Atelier "Bleu"', 'Orchard & Co', 'Café Étoile', 'Aurora \\ North', '東京 Motors', "Málaga Labs"]
TENANTS = ["north", "coast", "alpine", "delta"]
COUNTRIES = ["CA", "FR", "JP", "DE", "US"]
SITES = ["yul", "fra", "sfo", "sin"]

def wire(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)

def plan(topic, *lines):
    rows = [dict(source=topic, target="topic", op="topic", arg="")]
    for line in lines:
        dst, src, *rest = line.split()
        op, arg = (rest+["", ""])[:2]
        rows.append(dict(source=src, target=dst, op=op or "copy", arg=arg))
    return rows

PLANS = {
    "salesforce": plan("mi/salesforce/@headers.tenant/@payload.ChangeEventHeader.entityName/@payload.ChangeEventHeader.changeType",
        "headers.correlationId headers.traceId",
        "headers.replayId headers.replayId",
        "headers.transaction payload.ChangeEventHeader.transactionKey",
        "payload.account.ids payload.ChangeEventHeader.recordIds",
        "payload.account.name payload.Name trim",
        "payload.account.country payload.BillingCountry",
        "payload.change payload.ChangeEventHeader.changeType",
        "payload.fields payload.ChangeEventHeader.changedFields",
        "payload.records payload.ChangeEventHeader.recordIds count"),
    "order": plan("mi/orders/@headers.tenant/@payload.order.shipTo.country/@payload.order.id",
        "headers.correlationId headers.traceId",
        "headers.eventId headers.eventId",
        "headers.region payload.order.shipTo.country",
        "headers.tenant headers.tenant",
        "payload.orderId payload.order.id",
        "payload.customer.name payload.order.buyer.name trim",
        "payload.customer.loyalty payload.order.buyer.loyalty",
        "payload.currency payload.order.currency",
        "payload.totalCents payload.order.totalCents",
        "payload.lineCount payload.order.lines count",
        "payload.units payload.order.lines sum qty",
        "payload.skus payload.order.lines pluck sku"),
    "source": plan("mi/telemetry/@headers.site/@payload.device.id/@payload.measurements.0.kind",
        "headers.correlationId headers.traceId",
        "headers.sourceFile headers.file",
        "headers.site headers.site",
        "payload.sensor payload.device.id",
        "payload.observedAt payload.timestamp",
        "payload.primary.kind payload.measurements.0.kind",
        "payload.primary.value payload.measurements.0.value",
        "payload.channels payload.measurements pluck kind",
        "payload.readings payload.measurements",
        "payload.tags payload.device.tags"),
    "target": plan("mi/upsert/@headers.tenant/Order_Summary__c/@payload.orderId",
        "headers.correlationId headers.correlationId",
        "headers.idempotencyKey headers.eventId",
        "headers.externalId payload.orderId",
        "headers.tenant headers.tenant",
        "payload.Customer_Name__c payload.customer.name",
        "payload.Total_Cents__c payload.totalCents",
        "payload.Currency_Code__c payload.currency",
        "payload.Unit_Count__c payload.units",
        "payload.First_SKU__c payload.skus.0",
        "payload.Region__c headers.region",
        "payload.Loyalty__c payload.customer.loyalty"),
}

def salesforce(i):
    change = ("UPDATE", "CREATE", "UPDATE")[i%3]
    fields = [["Name","BillingCountry","Phone"], [], ["Name","BillingCountry"]][i%3]
    ids = [f"001{i*4+k:015d}" for k in range(3 if i%7==0 else 1)]
    tenant, trace, replay = TENANTS[i%4], f"cdc-{i:06}", str(790001+i)
    key, name, country = f"tx-{i:06}", NAMES[i%6], COUNTRIES[i%5]
    src = dict(headers=dict(tenant=tenant, traceId=trace, replayId=replay),
        payload=dict(ChangeEventHeader=dict(entityName="Account", recordIds=ids, changeType=change,
                    transactionKey=key, commitTimestamp=1767225600000+i*1000, sequenceNumber=1,
                    changedFields=fields), Name=f" {name} ", BillingCountry=country, Phone=None))
    dst = dict(topic=f"mi/salesforce/{tenant}/Account/{change}",
        headers=dict(correlationId=trace, replayId=replay, transaction=key),
        payload=dict(account=dict(ids=ids, name=name, country=country), change=change, fields=fields, records=len(ids)))
    return src, dst

def order(i):
    tenant, trace, eid = TENANTS[i%4], f"trace-{i:06}", f"evt-{i:06}"
    country, name, oid = COUNTRIES[i%5], NAMES[i%6], f"SO-{100001+i}"
    size = [4, 1, 12, 32][i%4]
    lines = [dict(sku=f"SKU-{(i*17+j)%999:03}", qty=1+(i+j)%7, unitPriceCents=1299+17*j,
                  options=dict(gift=(i+j)%3==0, bin=f"B{j%5}")) for j in range(size)]
    total = sum(v["qty"]*v["unitPriceCents"] for v in lines)
    loyalty = i%3==0
    currency = ["CAD","EUR","JPY","EUR","USD"][i%5]
    src = dict(headers=dict(tenant=tenant, traceId=trace, eventId=eid),
               payload=dict(order=dict(id=oid, buyer=dict(name=f"  {name} ", loyalty=loyalty),
                   shipTo=dict(country=country, expedited=i%2==1), currency=currency,
                   totalCents=total, lines=lines)))
    dst = dict(topic=f"mi/orders/{tenant}/{country}/{oid}",
               headers=dict(correlationId=trace, eventId=eid, region=country, tenant=tenant),
               payload=dict(orderId=oid, customer=dict(name=name, loyalty=loyalty), currency=currency,
                   totalCents=total, lineCount=size, units=sum(v["qty"] for v in lines),
                   skus=[v["sku"] for v in lines]))
    return src, dst

def source(i):
    site, sensor, epoch = SITES[i%4], f"rack-{10+i%87}", 1767225600+i
    trace = f"sample-{i:06}"
    readings = [dict(kind=k,value=v,unit=u) for k,v,u in
        [("temperature",178+i%110,"deciC"),("humidity",39+i%37,"pct"),("power",105+i%31,"W")][:3-i%3]]
    tags = ["cold-chain",f"aisle-{1+i%8}"]
    src = dict(headers=dict(site=site, traceId=trace, file="sensors.csv"),
               payload=dict(device=dict(id=sensor,tags=tags), timestamp=epoch, measurements=readings))
    dst = dict(topic=f"mi/telemetry/{site}/{sensor}/temperature",
               headers=dict(correlationId=trace, sourceFile="sensors.csv", site=site),
               payload=dict(sensor=sensor, observedAt=epoch, primary=dict(kind="temperature", value=178+i%110),
                   channels=[x["kind"] for x in readings], readings=readings, tags=tags))
    return src, dst

def target(i):
    # The upstream topic has been consumed by the subscription.
    event = order(i)[1]
    h, p = event["headers"], event["payload"]
    dst = dict(topic=f"mi/upsert/{h['tenant']}/Order_Summary__c/{p['orderId']}",
        headers=dict(correlationId=h["correlationId"], idempotencyKey=h["eventId"],
            externalId=p["orderId"], tenant=h["tenant"]),
        payload=dict(Customer_Name__c=p["customer"]["name"], Total_Cents__c=p["totalCents"],
            Currency_Code__c=p["currency"], Unit_Count__c=p["units"], First_SKU__c=p["skus"][0],
            Region__c=h["region"], Loyalty__c=p["customer"]["loyalty"]))
    return dict(headers=h,payload=p), dst

CASES = dict(salesforce=salesforce, order=order, source=source, target=target)

def main():
    DATA.mkdir(parents=True,exist_ok=True)
    for case, count in COUNTS.items():
        folder = EXAMPLES / case
        folder.mkdir(parents=True,exist_ok=True)
        spec = "[\n  "+",\n  ".join(wire(r) for r in PLANS[case])+"\n]\n"
        (DATA/f"{case}.json").write_text(spec)
        (folder/"plan.json").write_text(spec)
        inputs, truth = zip(*(CASES[case](i) for i in range(count)))
        for name, ext, rows in [("input","jsonl",inputs), ("output","expected",truth)]:
            lines = [wire(obj)+"\n" for obj in rows]
            (DATA/f"{case}.{ext}").write_text("".join(lines))
            (folder/f"{name}.jsonl").write_text("".join(lines[:4]))
    with (EXAMPLES/"source"/"sensors.csv").open("w",newline="") as file:
        csvout = csv.writer(file, lineterminator="\n")
        csvout.writerow("trace,site,device,tags,timestamp,kind,value,unit".split(","))
        for i in range(4):
            h, p = source(i)[0].values()
            for item in p["measurements"]:
                csvout.writerow([h["traceId"],h["site"],p["device"]["id"],"|".join(p["device"]["tags"]),
                                 p["timestamp"],item["kind"],item["value"],item["unit"]])

if __name__=="__main__":
    main()
