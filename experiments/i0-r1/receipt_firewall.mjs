// I0 R1 offline receipt firewall. No network, mining, persistence or authority.
function assess(r, seen = new Map()) {
  const fail = reason => ({status:"HOLD",reason,dispatch_authority:false,learning_authority:false,scientific_authority:false});
  const keys=["schema","id","source","artifact_sha256","kind","observed_at","work_units","cpu_ns","wall_ns","thermal_status","wall_energy_status"];
  if (!r || typeof r!=="object" || Array.isArray(r) || Object.keys(r).length!==keys.length || keys.some(k=>!Object.hasOwn(r,k))) return fail("SCHEMA");
  if(r.schema!=="janus.i0.r1.receipt.v1"||r.source!=="measurement_bench"||!["CONTROL","NEGATIVE_RESULT","OBSERVATION"].includes(r.kind)) return fail("ROUTE");
  if(typeof r.id!=="string"||!/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(r.id)||typeof r.artifact_sha256!=="string"||!/^[a-f0-9]{64}$/.test(r.artifact_sha256)) return fail("IDENTITY");
  if(typeof r.observed_at!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(r.observed_at)||!Number.isFinite(Date.parse(r.observed_at))||new Date(r.observed_at).toISOString()!==r.observed_at) return fail("CLOCK");
  if(![r.work_units,r.cpu_ns,r.wall_ns].every(Number.isSafeInteger)||r.work_units<=0||r.cpu_ns<0||r.wall_ns<=0) return fail("METRICS");
  if(r.thermal_status!=="UNKNOWN"||r.wall_energy_status!=="UNKNOWN") return fail("METROLOGY_NOT_VALIDATED");
  const canonical=JSON.stringify(keys.map(k=>r[k]));
  if(seen.has(r.id)) return fail(seen.get(r.id)===canonical?"DUPLICATE":"ID_CONFLICT");
  seen.set(r.id,canonical);
  return {status:"QUARANTINE",reason:"UNAUTHENTICATED_OFFLINE_RECEIPT",dispatch_authority:false,learning_authority:false,scientific_authority:false};
}
function selfTest() {
  const b={schema:"janus.i0.r1.receipt.v1",id:"12345678-1234-1234-1234-123456789abc",source:"measurement_bench",artifact_sha256:"a".repeat(64),kind:"CONTROL",observed_at:"2026-12-01T00:00:00.000Z",work_units:100,cpu_ns:1000,wall_ns:2000,thermal_status:"UNKNOWN",wall_energy_status:"UNKNOWN"};
  const checks=[
    ["valid quarantine",b,"UNAUTHENTICATED_OFFLINE_RECEIPT"],
    ["negative retained",{...b,kind:"NEGATIVE_RESULT"},"UNAUTHENTICATED_OFFLINE_RECEIPT"],
    ["raw payload rejected",{...b,raw:"secret"},"SCHEMA"],
    ["private source rejected",{...b,source:"private_measurement_substrate"},"ROUTE"],
    ["forged learning rejected",{...b,learning_authority:true},"SCHEMA"],
    ["bad digest",{...b,artifact_sha256:"abc"},"IDENTITY"],
    ["invalid calendar",{...b,observed_at:"2026-02-30T00:00:00.000Z"},"CLOCK"],
    ["zero work",{...b,work_units:0},"METRICS"],
    ["negative CPU",{...b,cpu_ns:-1},"METRICS"],
    ["zero wall",{...b,wall_ns:0},"METRICS"],
    ["thermal unsupported",{...b,thermal_status:"PASS"},"METROLOGY_NOT_VALIDATED"],
    ["energy unsupported",{...b,wall_energy_status:"PASS"},"METROLOGY_NOT_VALIDATED"]
  ];
  const results=checks.map(([name,record,expected])=>{let out=assess(record);return {name,pass:out.reason===expected&&!out.dispatch_authority&&!out.learning_authority&&!out.scientific_authority};});
  const seen=new Map();assess(b,seen);
  results.push({name:"duplicate",pass:assess(b,seen).reason==="DUPLICATE"},{name:"conflicting id",pass:assess({...b,cpu_ns:1001},seen).reason==="ID_CONFLICT"});
  if(results.some(x=>!x.pass)) throw Error(JSON.stringify(results));
  return results;
}
export { assess, selfTest };
console.log(JSON.stringify({scope:'OFFLINE_SYNTHETIC',checks:selfTest()},null,2));
