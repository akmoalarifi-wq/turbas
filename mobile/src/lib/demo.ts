/**
 * Demo mode: a small in-memory copy of the Terbas server so the app can be tried in a browser
 * with no server. Only used when EXPO_PUBLIC_DEMO=1. Mirrors backend/app/routers (same shapes).
 * Nothing leaves the page; data resets on reload.
 */
import seed from "./demo-data.json";

type Any = Record<string, any>;
export class DemoError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
const fail = (status: number, msg: string): never => { throw new DemoError(status, msg); };

const S = {
  commission_workshop: 0.15, commission_parts_commercial: 0.1, commission_genuine: 0.06, loyalty_workshop: 0.05, loyalty_shop: 0.02,
  point_value: 0.05, redemption_share: 0.5,
  no_show_limit: 3, no_show_suspend_days: 14,
  wallet_bonus: 0.01, wallet_bonus_company: 0.02, wallet_bonus_transfer: 0.03, topup_bonus_min: 500, tow_fee: 120, tow_driver_share: 100, tow_fee_round: 240, tow_driver_share_round: 200, tow_fee_hyd: 200,
  tow_driver_share_hyd: 150, tow_fee_hyd_round: 400, tow_driver_share_hyd_round: 300, tow_max_km: 25, fraud_penalty: 10000,
  objection_days_workshop: 3, objection_days_shop: 7,
  fee_to_workshop: 25, fee_to_customer: 35, silver: 3000, platinum: 10000, silver_bonus: 0.1, platinum_bonus: 0.2,
};

// ---------- data ----------
const db: Any = JSON.parse(JSON.stringify(seed));
const nextId: Record<string, number> = {};
const newId = (t: string) => {
  if (!nextId[t]) nextId[t] = (db[t] ?? []).reduce((m: number, r: Any) => Math.max(m, r.id), 0);
  return ++nextId[t];
};
for (const t of ["users", "cars", "orders", "messages", "points", "redemptions", "reviews", "warranty", "reports", "addons", "cancel_requests"]) db[t] = [];
const now = () => new Date().toISOString();
const byId = (t: string, id: number) => db[t].find((r: Any) => r.id === Number(id));

// fuller sample: more workshops and shops, prices for every service
(function enrich() {
  Object.assign(db.partners[0], { vat_number: "300000000000003", cr_number: "1010000000" }); // sample VAT-registered workshop
  const extra = [
    ["workshop", "WR-1003", 2, 4.3], ["workshop", "WR-1004", 3, 4.7],
    ["batteries", "BT-1001", 1, 4.4], ["oils", "OL-1001", 1, 4.6],
  ] as const;
  for (const [kind, code, area_id, google_rating] of extra)
    db.partners.push({ id: newId("partners"), kind, code, legal_name: `محل تجريبي ${code}`, phone: "", area_id, map_url: "", google_rating, active: true });
  const base: Record<string, number> = { mechanics: 180, transmission: 300, oil_service: 40, electrical: 120, cooling: 150,
    ac: 160, brakes: 110, suspension: 150, tires_svc: 30, body: 350, diagnostics: 100, programming: 250 };
  const rootOf = (catId: number): string => {
    const c = byId("categories", catId);
    return c.parent_id ? byId("categories", c.parent_id).slug : c.slug;
  };
  const shops = db.partners.filter((p: Any) => p.kind === "workshop");
  db.services.forEach((s: Any, i: number) => {
    const b = base[rootOf(s.category_id)] ?? 150;
    shops.forEach((p: Any, j: number) => {
      if ((i + j) % 4 === 3) return; // not every workshop does every job
      if (db.offers.some((o: Any) => o.partner_id === p.id && o.service_def_id === s.id)) return;
      db.offers.push({ id: newId("offers"), partner_id: p.id, service_def_id: s.id, price: Math.round(b * (0.8 + ((i * 7 + j * 13) % 9) / 10) / 5) * 5,
        duration_days: 1, warranty_days: [30, 60, 90, 180][(i + j) % 4], includes: "", excludes: "", fits_brand_id: null,
        fits_model_id: null, fits_group: null, fits_cylinders: null, fits_fuel: null, active: true });
    });
  });
  const pid = (code: string) => db.partners.find((p: Any) => p.code === code).id;
  // prices that differ by car: European and American cars cost more for some jobs, one model needs programming
  const svc = (name: string) => db.services.find((x: Any) => x.name === name).id;
  const model = (en: string) => db.models.find((m: Any) => m.name_en === en);
  const scoped = (code: string, service: string, price: number, fit: Any) => db.offers.push({ id: newId("offers"), partner_id: pid(code),
    service_def_id: svc(service), price, duration_days: 1, warranty_days: 90, includes: "", excludes: "", fits_brand_id: null,
    fits_model_id: null, fits_group: null, fits_cylinders: null, fits_fuel: null, active: true, ...fit });
  for (const code of ["WR-1001", "WR-1002"]) {
    scoped(code, "تغيير فحمات أمامية", code === "WR-1001" ? 280 : 260, { fits_group: "european" });
    scoped(code, "تغيير فحمات أمامية", code === "WR-1001" ? 190 : 170, { fits_group: "american" });
    scoped(code, "تغيير زيت المحرك", 90, { fits_group: "european" });
  }
  scoped("WR-1001", "تغيير فحمات أمامية", 420, { fits_model_id: model("X5").id, includes: "يشمل برمجة الفحمات بالكمبيوتر" });
  scoped("WR-1001", "تغيير فحمات خلفية", 380, { fits_brand_id: model("X5").brand_id, includes: "يشمل برمجة فرامل اليد الكهربائية" });
  const P = (partner: string, x: Any) => db.products.push({ id: newId("products"), partner_id: pid(partner), grade: "", part_number: "",
    warranty_days: 0, tire_width: null, tire_aspect: null, tire_rim: null, battery_ah: null, viscosity: null, volume_l: null,
    fits_brand_id: null, fits_model_id: null, fits_generation_id: null, stock: 10, active: true, ...x });
  P("TY-1001", { kind: "tires", name: "كفر ميشلان Primacy 215/55R17", brand: "ميشلان", price: 520, warranty_days: 365, tire_width: 215, tire_aspect: 55, tire_rim: 17 });
  P("TY-1001", { kind: "tires", name: "كفر بريجستون Dueler 265/65R17", brand: "بريجستون", price: 610, warranty_days: 365, tire_width: 265, tire_aspect: 65, tire_rim: 17 });
  P("TY-1001", { kind: "tires", name: "كفر يوكوهاما 205/65R15", brand: "يوكوهاما", price: 330, warranty_days: 365, tire_width: 205, tire_aspect: 65, tire_rim: 15 });
  P("BT-1001", { kind: "batteries", name: "بطارية فارتا 70 أمبير", brand: "فارتا", price: 420, warranty_days: 365, battery_ah: 70 });
  P("BT-1001", { kind: "batteries", name: "بطارية أمرون 100 أمبير", brand: "أمرون", price: 560, warranty_days: 540, battery_ah: 100 });
  P("OL-1001", { kind: "oils", name: "زيت موبيل 1 5W-30", brand: "موبيل", price: 185, viscosity: "5W-30", volume_l: 4 });
  P("OL-1001", { kind: "oils", name: "زيت شل هيلكس 10W-40", brand: "شل", price: 120, viscosity: "10W-40", volume_l: 4 });
  const cam = model("Camry"), camGen = db.generations.find((g: Any) => g.model_id === cam.id && g.year_from === 2018);
  P("PR-1001", { kind: "parts", name: "فحمات أمامية كامري 2018-2024", brand: "تويوتا", grade: "أصلي", part_number: "04465-06180", price: 280, warranty_days: 90,
    fits_brand_id: cam.brand_id, fits_model_id: cam.id, fits_generation_id: camGen?.id ?? null });
  P("PR-1001", { kind: "parts", name: "فلتر زيت تويوتا", brand: "تويوتا", grade: "أصلي", part_number: "04152-YZZA6", price: 35, fits_brand_id: cam.brand_id });
  P("PR-1001", { kind: "parts", name: "فحمات أمامية باترول 2010-2024", brand: "نيسان", grade: "أصلي", part_number: "D1060-1LB0A", price: 340, warranty_days: 90,
    fits_brand_id: model("Patrol").brand_id, fits_model_id: model("Patrol").id });
  P("PR-1001", { kind: "parts", name: "مساحات زجاج عامة", brand: "بوش", price: 45 });
  for (const p of db.products) p.image_url = null;

  // a sample customer with history so the workshop app has orders to show
  const u = { id: newId("users"), name: "سعد", phone: "+966500000099" };
  db.users.push(u);
  const camry = db.models.find((m: Any) => m.name_en === "Camry");
  const car = { id: newId("cars"), user_id: u.id, brand_id: camry.brand_id, model_id: camry.id, generation_id: null, year: 2020,
    cylinders: 4, fuel: "petrol", color: "أبيض", is_default: true };
  db.cars.push(car);
  db.points.push({ id: newId("points"), user_id: u.id, points: 450, reason: "طلبات سابقة", order_id: null, created_at: now() });
  const wr = pid("WR-1001");
  const offer = (name: string) => db.offers.find((o: Any) => o.partner_id === wr && byId("services", o.service_def_id).name === name)
    ?? db.offers.find((o: Any) => o.partner_id === wr);
  const mk = (name: string, status: string, msgs: string[]) => {
    const off = offer(name);
    const o = { id: newId("orders"), user_id: u.id, car_id: car.id, car_summary: carSummary(car), partner_id: wr, offer_id: off.id,
      product_id: null, title: byId("services", off.service_def_id).name, quantity: 1, delivery_option: "pickup", delivery_address: "",
      payment_method: "cash", payment_status: "unpaid", status, labor_price: off.price, parts_price: 0, delivery_fee: 0,
      points_discount: 0, total: off.price, commission_rate: S.commission_workshop, loyalty_rate: S.loyalty_workshop,
      duration_days: off.duration_days, confirmed_at: status === "confirmed" ? now() : null, no_show: false, warranty_days: off.warranty_days,
      appointment_at: null, delivered_at: null, created_at: now(), cancel_reason: "", points_awarded: false,
      customer_note: status === "pending_confirm" ? "فيه صوت صفير لما أدعس فرامل" : "" };
    db.orders.push(o);
    msgs.forEach((body, i) => db.messages.push({ id: newId("messages"), order_id: o.id, sender_role: i % 2 ? "partner" : "customer", body, created_at: now() }));
  };
  mk("تغيير فحمات أمامية", "pending_confirm", ["السلام عليكم، أقدر أجي بكرة العصر؟"]);
  mk("فحص مكيف", "confirmed", ["المكيف يطلع هوا حار", "حياك بكرة الساعة 5، نفحصه ونعلمك"]);
})();

function carSummary(car: Any) {
  const b = car.brand_id ? byId("brands", car.brand_id) : null, m = car.model_id ? byId("models", car.model_id) : null;
  return `${b?.name_ar ?? car.custom_make ?? ""} ${m?.name_ar ?? car.custom_model ?? ""} ${car.year} · ${car.cylinders} سلندر`;
}
// what we know fits a car (services.car_fit): sourced sizes only, the owner's own battery amps otherwise
function carFit(car: Any) {
  const g = car.generation_id ? byId("generations", car.generation_id) : car.model_id
    ? db.generations.find((x: Any) => x.model_id === car.model_id && x.year_from <= car.year && x.year_to >= car.year) : null;
  const sizes = g?.tire_sizes ? String(g.tire_sizes).split(",").filter(Boolean) : [];
  const confirmed = !!(g && (g.battery_group || g.battery_ah) && g.battery_source);
  return { listed: !!car.model_id, generation_id: g?.id ?? null, battery_group: confirmed ? g.battery_group : "",
    battery_ah: confirmed ? g.battery_ah : car.battery_ah ?? null, battery_confirmed: confirmed,
    battery_from_owner: !confirmed && !!car.battery_ah, tire_sizes: sizes, tire_confirmed: !!(sizes.length && g.tire_source) };
}

// ---------- helpers mirrored from services.py ----------
const pointsBalance = (uid: number) => db.points.filter((e: Any) => e.user_id === uid).reduce((s: number, e: Any) => s + e.points, 0);
const annualSpend = (uid: number) => {
  const since = Date.now() - 365 * 864e5;
  return db.orders.filter((o: Any) => o.user_id === uid && o.status === "delivered" && o.payment_status === "paid"
    && Date.parse(o.delivered_at) >= since).reduce((s: number, o: Any) => s + o.total, 0);
};
const tierFor = (spend: number) => spend >= S.platinum ? { tier: "platinum", tier_name: "بلاتيني", bonus: S.platinum_bonus, next_at: null }
  : spend >= S.silver ? { tier: "silver", tier_name: "فضي", bonus: S.silver_bonus, next_at: S.platinum }
  : { tier: "normal", tier_name: "عادي", bonus: 0, next_at: S.silver };
function awardPoints(o: Any) {
  if (o.points_awarded || o.status !== "delivered" || o.payment_status !== "paid") return;
  if (!o.loyalty_rate || o.company_id) { o.points_awarded = true; return; } // company orders earn no personal points
  // points follow what the order paid into the loyalty fund: 1 per SAR at workshops, 1 per 2.5 SAR at shops
  const base = Math.floor((partnerBase(o) * o.loyalty_rate) / S.point_value + 1e-9);
  const pts = base + Math.floor(base * tierFor(annualSpend(o.user_id)).bonus + 1e-9);
  if (pts > 0) db.points.push({ id: newId("points"), user_id: o.user_id, points: pts, reason: `طلب #${o.id}`, order_id: o.id, created_at: now() });
  o.points_awarded = true;
}
function commitment(pid: number) {
  const done = db.orders.filter((o: Any) => o.partner_id === pid && o.status === "delivered");
  const late = done.filter((o: Any) => o.confirmed_at && o.delivered_at && o.duration_days
    && Date.parse(o.delivered_at) - Date.parse(o.confirmed_at) > (o.duration_days + 1) * 864e5).length;
  const cancels = db.cancel_requests.filter((r: Any) => r.partner_id === pid && r.status === "approved").length;
  const total = done.length + cancels;
  return total ? Math.round((100 * (done.length - late)) / total) : null;
}
function ratings(pid: number) {
  const rs = db.reviews.filter((r: Any) => r.partner_id === pid);
  const ws = db.warranty.filter((w: Any) => w.partner_id === pid && w.needed_warranty);
  const c = commitment(pid);
  const avg = rs.length ? rs.reduce((s: number, r: Any) => s + (r.dealing + r.quality + r.timeliness) / 3, 0) / rs.length : null;
  return {
    app_rating: avg === null ? null : Math.round(avg * (c ?? 100)) / 100,
    commitment_pct: c,
    reviews: rs.length,
    warranty_honored_pct: ws.length ? Math.round((ws.filter((w: Any) => w.honored).length / ws.length) * 100) : null,
  };
}
const publicPartner = (p: Any) => ({ code: p.code, kind: p.kind, area: byId("areas", p.area_id)?.name ?? "", google_rating: p.google_rating, ...ratings(p.id) });
export function maskContacts(text: string) {
  const t = text.replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
  return t.replace(/(?:\+|00)?\s*(?:966|0)?\s*5(?:[\s-]?\d){8}/g, "[رقم محجوب]").replace(/(?:https?:\/\/|wa\.me\/|www\.)\S+/gi, "[رابط محجوب]");
}
function sortRows(rows: Any[], sort?: string) {
  const r = (x: Any) => x.provider.app_rating ?? x.provider.google_rating ?? 0;
  if (sort === "price_asc") rows.sort((a, b) => a.price - b.price);
  if (sort === "price_desc") rows.sort((a, b) => b.price - a.price);
  if (sort === "rating_desc") rows.sort((a, b) => r(b) - r(a));
  if (sort === "rating_asc") rows.sort((a, b) => r(a) - r(b));
  return rows;
}
function offerFit(o: Any, brandId?: number | null, modelId?: number | null, group?: string | null, cyl?: number | null, fuel?: string | null) {
  if (o.fits_model_id && o.fits_model_id !== modelId) return null;
  if (o.fits_brand_id && o.fits_brand_id !== brandId) return null;
  if (o.fits_group && o.fits_group !== group) return null;
  if (o.fits_cylinders != null && cyl != null && o.fits_cylinders !== cyl) return null;
  if (o.fits_fuel && fuel && o.fits_fuel !== fuel) return null;
  return (o.fits_model_id ? 8 : 0) + (o.fits_brand_id ? 4 : 0) + (o.fits_group ? 2 : 0) + (o.fits_cylinders != null || o.fits_fuel ? 1 : 0);
}
const brandGroup = (brandId?: number | null) => (brandId ? byId("brands", brandId)?.group || null : null);
function bestOfferForCar(partnerId: number, sdId: number, car: Any) {
  const g = brandGroup(car.brand_id);
  let best: Any | null = null, bestSc = -1;
  for (const o of db.offers) {
    if (o.partner_id !== partnerId || o.service_def_id !== sdId || !o.active) continue;
    const sc = offerFit(o, car.brand_id, car.model_id, g, car.cylinders, car.fuel);
    if (sc !== null && (sc > bestSc || (sc === bestSc && o.id < best!.id))) { best = o; bestSc = sc; }
  }
  return best;
}
const catAndKids = (id: number) => db.categories.filter((c: Any) => c.id === id || c.parent_id === id).map((c: Any) => c.id);

// ---------- session ----------
type Who = { role: "customer" | "partner"; id: number } | null;
let who: Who = null;
const tokens: Record<string, Who> = {};
const needCustomer = () => (who?.role === "customer" ? who.id : fail(401, "سجّل دخولك"));
const needPartner = () => (who?.role === "partner" ? who.id : fail(401, "سجّل دخولك"));

db.objections = []; db.genuine_invoices = []; db.settlements = [];
const windowOpen = (o: Any) => o.status === "delivered" && !!o.objection_until && Date.parse(o.objection_until) > Date.now();
function orderView(o: Any, role: string) {
  const d: Any = {
    id: o.id, title: o.title, status: o.status, payment_status: o.payment_status, payment_method: o.payment_method,
    labor_price: o.labor_price, parts_price: o.parts_price, quantity: o.quantity, delivery_option: o.delivery_option,
    delivery_fee: o.delivery_fee, points_discount: o.points_discount, total: o.total, warranty_days: o.warranty_days,
    car: o.car_summary, appointment_at: o.appointment_at, delivered_at: o.delivered_at, created_at: o.created_at,
    cancel_reason: o.cancel_reason, note: o.customer_note ?? "", no_show: !!o.no_show,
    tow: !!o.tow, tow_fee: o.tow_fee ?? 0, tow_trip: o.tow ? o.tow_trip ?? "round" : "", tow_truck: o.tow ? o.tow_truck ?? "regular" : "", approval: o.approval ?? "none", company: !!o.company_id,
    objection: (() => { const ob = db.objections.find((x: Any) => x.order_id === o.id); return ob ? { status: ob.status, reason: ob.reason, note: ob.note } : null; })(),
    objection_until: o.objection_until ?? null,
    can_object: role === "customer" && !db.objections.some((x: Any) => x.order_id === o.id) && o.payment_status === "paid" && windowOpen(o),
    money_held: o.status === "delivered" && (db.objections.some((x: Any) => x.order_id === o.id && x.status === "open") || windowOpen(o)),
    photos: o.photos ?? {}, photos_required: needsPhotos(o), has_invoice: o.status === "delivered" && o.payment_status === "paid",
    addons: db.addons.filter((a: Any) => a.order_id === o.id).map(({ id, kind, title, price, reason, status }: Any) => ({ id, kind, title, price, reason, status })),
  };
  const p = byId("partners", o.partner_id);
  const confirmed = ["confirmed", "in_progress", "delivered"].includes(o.status);
  if (role === "customer") {
    d.provider_code = p.code;
    d.delivery_address = o.delivery_address;
    d.tow_address = o.tow_address ?? "";
    if (confirmed) d.provider_map_url = p.map_url;
    d.can_review = o.status === "delivered" && o.payment_status === "paid" && !db.reviews.some((r: Any) => r.order_id === o.id);
    d.can_review_warranty = false;
  } else {
    const u = byId("users", o.user_id);
    d.customer_name = u?.name ? u.name.split(" ")[0] : "عميل";
    d.commission_rate = o.commission_rate;
    d.commission = Math.round(partnerBase(o) * o.commission_rate * 100) / 100;
    d.loyalty_rate = o.loyalty_rate ?? 0;
    d.loyalty = Math.round(partnerBase(o) * (o.loyalty_rate ?? 0) * 100) / 100;
    const cr = [...db.cancel_requests].reverse().find((r: Any) => r.order_id === o.id);
    d.cancel_request = cr ? { status: cr.status, reason: cr.reason, note: "" } : null;
    if (o.delivery_address && confirmed) d.delivery_address = o.delivery_address;
    if (o.tow && confirmed) d.tow_address = o.tow_address;
    d.points_payout_from_terbas = db.redemptions.find((r: Any) => r.order_id === o.id)?.platform_payout ?? 0;
  }
  return d;
}
const isPartReplacement = (name: string) =>
  !["زيت", "ماء", "فريون", "مواقع", "نيتروجين"].some((w) => name.includes(w)) && (name.startsWith("تغيير") || name.includes("تركيب"));
const needsPhotos = (o: Any) => !!o.offer_id && isPartReplacement(byId("services", byId("offers", o.offer_id).service_def_id).name);
const PHOTO_KINDS = ["old_before", "old_after", "new_before", "new_after"];
function loadOrder(id: number) {
  const o = byId("orders", id);
  const ok = o && ((who?.role === "customer" && (o.user_id === who.id || (!!o.company_id && o.company_id === userOf(who.id)?.company_id)))
    || (who?.role === "partner" && o.partner_id === who.id && !["pending", "rejected"].includes(o.approval)));
  return ok ? o : fail(404, "الطلب غير موجود");
}
const towKey = (truck: string, trip: string) => `tow_fee${truck === "hydraulic" ? "_hyd" : ""}${trip === "round" ? "_round" : ""}`;
// the tow goes to the driver and Terbas, so it isn't the workshop's sale
const partnerBase = (o: Any) => Math.round((o.total - (o.tow_fee ?? 0)) * 100) / 100;
const recompute = (o: Any) => { o.total = Math.round((o.labor_price + o.parts_price + o.delivery_fee + (o.tow_fee ?? 0) - o.points_discount) * 100) / 100; };

// ---------- fleet and wallets ----------
db.companies = []; db.wallet = []; db.topups = [];
const r2 = (x: number) => Math.round(x * 100) / 100;
const userOf = (uid: number) => byId("users", uid);
const companyOf = (uid: number) => { const u = userOf(uid); return u?.company_id ? byId("companies", u.company_id) : null; };
// a company member works with the company's cars; their own cars come back when they leave
const carOk = (car: Any, uid: number) => !!car && (userOf(uid)?.company_id ? car.company_id === userOf(uid).company_id
  : !car.company_id && car.user_id === uid);
const myCars = (uid: number) => db.cars.filter((c: Any) => carOk(c, uid));
const walletOwner = (uid: number): [string, number] => { const c = companyOf(uid); return c ? ["company", c.id] : ["user", uid]; };
const walletBalance = (t: string, id: number) => r2(db.wallet.filter((e: Any) => e.owner_type === t && e.owner_id === id).reduce((a: number, e: Any) => a + e.amount, 0));
const walletAdd = (t: string, id: number, amount: number, kind: string, note: string, order_id: number | null = null, bucket = "cash") =>
  db.wallet.push({ id: newId("wallet"), owner_type: t, owner_id: id, amount: r2(amount), kind, note, order_id, bucket, created_at: now() });
const walletParts = (t: string, id: number) => {
  const mine = db.wallet.filter((e: Any) => e.owner_type === t && e.owner_id === id);
  const sum = (b: string) => r2(mine.filter((e: Any) => e.bucket === b).reduce((a: number, e: Any) => a + e.amount, 0));
  return { cash: sum("cash"), gift: sum("gift") };
};
function walletCharge(uid: number, amount: number, orderId: number, note: string) {
  if (amount <= 0) return;
  const [t, id] = walletOwner(uid);
  const floor = t === "company" && byId("companies", id).billing === "monthly" ? -byId("companies", id).credit_limit : 0;
  const { cash, gift } = walletParts(t, id);
  if (cash + gift - amount < floor - 1e-9) fail(402, "الرصيد ما يكفي. اشحن المحفظة أو اختر طريقة دفع ثانية");
  const fromGift = Math.min(amount - Math.min(amount, Math.max(cash, 0)), Math.max(gift, 0)); // cash first, the gift last
  if (amount - fromGift > 0) walletAdd(t, id, -(amount - fromGift), "spend", note, orderId, "cash");
  if (fromGift > 0) walletAdd(t, id, -fromGift, "spend", note, orderId, "gift");
}
db.withdrawals = [];
// The top-up gift, as the server works it out (services.gift_book): each top-up's cash is a lot with its gift rate;
// orders spend the oldest cash, a withdrawal takes the newest. A withdrawal of X takes back only the gift of X at its
// lot's rate; the gift of cash really spent stays, for orders only.
type Lot = [number, number];
function takeLots(lots: Lot[], amount: number, lifo: boolean): [number, number][] {
  const out: [number, number][] = []; let left = amount;
  const idx = lots.map((_, i) => i); if (lifo) idx.reverse();
  for (const i of idx) {
    if (left <= 1e-9) break;
    const part = Math.min(left, lots[i][0]);
    if (part > 0) { lots[i][0] -= part; out.push([i, part]); left -= part; }
  }
  return out;
}
function restoreLots(lots: Lot[], used: [number, number][], amount: number) {
  let left = amount;
  while (used.length && left > 1e-9) {
    const [i, part] = used[used.length - 1], back = Math.min(part, left);
    lots[i][0] += back; left -= back;
    if (back >= part - 1e-9) used.pop(); else used[used.length - 1] = [i, part - back];
  }
  return left;
}
function giftBook(t: string, id: number, withdrawNow = 0) {
  const rows = db.wallet.filter((e: Any) => e.owner_type === t && e.owner_id === id);
  const bonusOf: Record<string, number> = {};
  rows.forEach((e: Any, k: number) => { if (e.kind === "bonus") { const key = e.ref_id ?? `row${k - 1}`; bonusOf[key] = (bonusOf[key] ?? 0) + e.amount; } });
  const lots: Lot[] = [], used: Record<string, [number, number][]> = {}, basis: Record<string, number> = {};
  let granted = 0, giftSpent = 0, ledgerGift = 0, taken = 0, cash = 0;
  rows.forEach((e: Any, k: number) => {
    if (e.bucket === "gift") {
      ledgerGift += e.amount;
      if (e.kind === "bonus") granted += e.amount; else if (["spend", "refund"].includes(e.kind)) giftSpent -= e.amount;
      return;
    }
    cash += e.amount;
    if (e.kind === "clawback") taken -= e.amount;
    if (e.kind === "topup" && e.amount > 0) lots.push([e.amount, (bonusOf[e.ref_id ?? `row${k}`] ?? 0) / e.amount]);
    else if (e.kind === "spend" && e.amount < 0) (used[`o${e.order_id}`] ??= []).push(...takeLots(lots, -e.amount, false));
    else if (e.kind === "refund" && e.amount > 0 && e.order_id != null) {
      const rest = restoreLots(lots, used[`o${e.order_id}`] ?? [], e.amount); if (rest > 1e-9) lots.push([rest, 0]);
    } else if (["withdraw", "clawback"].includes(e.kind) && e.amount < 0) {
      const got = takeLots(lots, -e.amount, true);
      (used[`${e.kind}${e.ref_id}`] ??= []).push(...got);
      if (e.kind === "withdraw") basis[e.ref_id] = (basis[e.ref_id] ?? 0) + got.reduce((a, [i, part]) => a + part * lots[i][1], 0);
    } else if (e.amount > 0) lots.push([e.amount, 0]);
    else if (e.amount < 0) takeLots(lots, -e.amount, true);
  });
  const copy = lots.map(([a, r]) => [a, r] as Lot);
  const nowBasis = withdrawNow ? takeLots(copy, withdrawNow, true).reduce((a, [i, part]) => a + part * copy[i][1], 0) : 0;
  const entitled = granted - Object.values(basis).reduce((a, b) => a + b, 0) - nowBasis, desired = entitled - giftSpent;
  return { cash: r2(cash), gift: r2(ledgerGift), keepGift: r2(Math.max(desired, 0)), owed: r2(Math.max(0, -desired)), taken: r2(taken) };
}
function withdrawalQuote(t: string, id: number, amount: number) {
  const b = giftBook(t, id, amount);
  const clawback = r2(Math.max(0, b.owed - b.taken)), forfeit = r2(Math.max(0, b.gift - b.keepGift));
  return { ok: amount + clawback <= b.cash + 1e-9, clawback, forfeit, giftAfter: r2(b.gift - forfeit) };
}
function withdrawable(t: string, id: number) {
  const cash = giftBook(t, id).cash;
  if (cash <= 0) return 0;
  if (withdrawalQuote(t, id, cash).ok) return r2(cash);
  let lo = 0, hi = cash;
  for (let n = 0; n < 40; n++) { const mid = (lo + hi) / 2; if (withdrawalQuote(t, id, mid).ok) lo = mid; else hi = mid; }
  return Math.floor(lo * 100) / 100;
}
function settleGift(t: string, id: number) {
  const b = giftBook(t, id), extra = r2(b.gift - b.keepGift);
  if (extra > 0.005) walletAdd(t, id, -extra, "forfeit", "هدية مبلغ مسحوب", null, "gift");
  const over = r2(b.taken - b.owed);
  if (over > 0.005) walletAdd(t, id, over, "clawback", "إرجاع خصم الهدية");
}
function walletRefund(o: Any) {
  let owner: [string, number] | null = null;
  for (const b of ["cash", "gift"]) {
    const spent = db.wallet.filter((e: Any) => e.order_id === o.id && e.bucket === b);
    const net = -spent.reduce((a: number, e: Any) => a + e.amount, 0);
    if (net <= 0) continue;
    owner = [spent[0].owner_type, spent[0].owner_id];
    walletAdd(owner[0], owner[1], net, "refund", "إرجاع طلب ملغي", o.id, b); // gift back to gift, never to cash
  }
  if (owner) settleGift(owner[0], owner[1]);
}
const companySpend = (cid: number, since: Date) => r2(db.orders.filter((o: Any) => o.company_id === cid && o.status !== "cancelled"
  && !["pending", "rejected"].includes(o.approval) && Date.parse(o.created_at) >= since.getTime()).reduce((a: number, o: Any) => a + o.total, 0));
const bonusRate = (t: string, method: string, amount: number) => (["transfer", "sadad"].includes(method) && amount >= S.topup_bonus_min
  ? S.wallet_bonus_transfer : t === "company" ? S.wallet_bonus_company : S.wallet_bonus);
const KIND_NAMES: Record<string, string> = { parts: "قطع غيار", tires: "كفرات", batteries: "بطاريات", oils: "زيوت" };
function maintenance(cars: Any[]) {
  const ids = cars.map((c) => c.id);
  const orders = db.orders.filter((o: Any) => ids.includes(o.car_id) && o.status === "delivered")
    .sort((a: Any, b: Any) => String(b.delivered_at).localeCompare(String(a.delivered_at)));
  const perCar: Any = Object.fromEntries(cars.map((c) => [c.id, { car_id: c.id, label: carSummary(c), plate: c.plate ?? "", total: 0, count: 0, last_at: null }]));
  const perSys: Record<string, number> = {};
  const timeline: Any[] = [];
  for (const o of orders) {
    let system = "أخرى";
    if (o.offer_id) {
      const cat = byId("categories", byId("services", byId("offers", o.offer_id).service_def_id).category_id);
      system = (cat.parent_id ? byId("categories", cat.parent_id) : cat).name;
    } else if (o.product_id) system = KIND_NAMES[byId("products", o.product_id).kind] ?? system;
    const cost = r2(o.total + o.points_discount);
    const r = perCar[o.car_id];
    r.total = r2(r.total + cost); r.count += 1; r.last_at = r.last_at ?? o.delivered_at;
    perSys[system] = r2((perSys[system] ?? 0) + cost);
    timeline.push({ order_id: o.id, car_id: o.car_id, title: o.title, system, paid: o.total, cost, at: o.delivered_at });
  }
  const carsOut = Object.values(perCar).sort((a: Any, b: Any) => b.total - a.total) as Any[];
  return { cars: carsOut, systems: Object.entries(perSys).map(([name, total]) => ({ name, total })).sort((a, b) => b.total - a.total),
    total: r2(carsOut.reduce((a, c) => a + c.total, 0)), timeline: timeline.slice(0, 100) };
}
// a sample company: the manager logs in with a number ending in 77, a driver with one ending in 78
(function sampleCompany() {
  const c = { id: newId("companies"), name: "شركة النقل السريع (تجربة)", billing: "prepaid", credit_limit: 0, approval_limit: 500,
    monthly_budget: 8000, annual_budget: 80000, auto_assign: false };
  db.companies.push(c);
  const mgr = { id: newId("users"), name: "فهد", phone: "+966500000077", company_id: c.id, company_role: "manager" };
  const drv = { id: newId("users"), name: "ماجد", phone: "+966500000078", company_id: c.id, company_role: "member" };
  db.users.push(mgr, drv);
  const model = (en: string) => db.models.find((m: Any) => m.name_en === en);
  const mkCar = (en: string, year: number, plate: string, def: boolean) => {
    const m = model(en);
    const car = { id: newId("cars"), user_id: mgr.id, company_id: c.id, brand_id: m.brand_id, model_id: m.id, generation_id: null, year,
      cylinders: 4, fuel: en === "Hilux" ? "diesel" : "petrol", color: "أبيض", is_default: def, plate };
    db.cars.push(car);
    return car;
  };
  const cars = [mkCar("Hilux", 2021, "أ ب ج 1234", true), mkCar("Hiace", 2019, "د هـ و 5678", false), mkCar("Camry", 2022, "ر س ص 9012", false)];
  walletAdd("company", c.id, 10000, "topup", "تحويل بنكي");
  walletAdd("company", c.id, 300, "bonus", "3%", null, "gift");
  const wr = db.partners.find((p: Any) => p.code === "WR-1001").id;
  const svc = (name: string) => db.offers.find((o: Any) => o.partner_id === wr && byId("services", o.service_def_id).name === name)
    ?? db.offers.find((o: Any) => o.partner_id === wr);
  const day = (n: number) => new Date(Date.now() - n * 86400000).toISOString();
  const past: [Any, string, number][] = [[cars[0], "تغيير زيت المحرك", 40], [cars[0], "تغيير فحمات أمامية", 25], [cars[1], "فحص مكيف", 12],
    [cars[2], "تغيير زيت المحرك", 8], [cars[1], "تغيير فحمات خلفية", 3]];
  for (const [car, name, ago] of past) {
    const off = svc(name);
    const o = { id: newId("orders"), user_id: drv.id, company_id: c.id, car_id: car.id, car_summary: carSummary(car), partner_id: wr, offer_id: off.id,
      product_id: null, title: byId("services", off.service_def_id).name, quantity: 1, delivery_option: "pickup", delivery_address: "",
      payment_method: "company", payment_status: "paid", status: "delivered", labor_price: off.price, parts_price: 0, delivery_fee: 0,
      points_discount: 0, total: off.price, commission_rate: S.commission_workshop, loyalty_rate: S.loyalty_workshop, approval: "none",
      tow: false, tow_fee: 0, tow_address: "", duration_days: 1, confirmed_at: day(ago), no_show: false, warranty_days: off.warranty_days,
      appointment_at: null, delivered_at: day(ago), created_at: day(ago), cancel_reason: "", points_awarded: true, customer_note: "",
      photos: { old_before: "", old_after: "", new_before: "", new_after: "" } };
    db.orders.push(o);
    walletAdd("company", c.id, -o.total, "spend", o.title, o.id);
  }
  // one big job waiting for the manager's approval
  const big = db.offers.filter((o: Any) => o.partner_id === wr && o.price > c.approval_limit && !o.fits_group && !o.fits_brand_id && !o.fits_model_id)
    .sort((a: Any, b: Any) => a.price - b.price)[0];
  if (big) {
    const o = { id: newId("orders"), user_id: drv.id, company_id: c.id, car_id: cars[1].id, car_summary: carSummary(cars[1]), partner_id: wr,
      offer_id: big.id, product_id: null, title: byId("services", big.service_def_id).name, quantity: 1, delivery_option: "pickup",
      delivery_address: "", payment_method: "company", payment_status: "unpaid", status: "pending_confirm", labor_price: big.price,
      parts_price: 0, delivery_fee: 0, points_discount: 0, total: big.price + S.tow_fee, commission_rate: S.commission_workshop,
      loyalty_rate: S.loyalty_workshop, approval: "pending", tow: true, tow_trip: "one_way", tow_truck: "regular", tow_fee: S.tow_fee, tow_address: "حي المصانع، مستودع الشركة",
      duration_days: 1, confirmed_at: null, no_show: false, warranty_days: big.warranty_days, appointment_at: null, delivered_at: null,
      created_at: now(), cancel_reason: "", points_awarded: false, customer_note: "الهايس يطلع دخان وقت التشغيل" };
    db.orders.push(o);
    walletAdd("company", c.id, -o.total, "spend", o.title, o.id);
  }
})();

// ---------- genuine parts ----------
const isGenuineGrade = (g: string) => (g ?? "").trim().replace(/[أإآ]/g, "ا").replace(/ى/g, "ي") === "اصلي";
function genuineLeft(x: Any) {
  if (x.kind !== "parts" || !isGenuineGrade(x.grade) || !byId("partners", x.partner_id)?.genuine_terms_at) return 0;
  const bought = db.genuine_invoices.filter((i: Any) => i.product_id === x.id && i.status === "approved").reduce((a: number, i: Any) => a + i.quantity, 0);
  const sold = db.orders.filter((o: Any) => o.product_id === x.id && o.genuine && !["cancelled", "refunded"].includes(o.status))
    .reduce((a: number, o: Any) => a + o.quantity, 0);
  return Math.max(0, bought - sold);
}
const shownGrade = (x: Any) => (x.kind === "parts" && isGenuineGrade(x.grade) && genuineLeft(x) <= 0 ? "تجاري" : x.grade);
// the sample parts shop already has its dealer invoices for its genuine parts
(function sampleGenuine() {
  const pr = db.partners.find((p: Any) => p.code === "PR-1001");
  pr.genuine_terms_at = now();
  for (const x of db.products.filter((y: Any) => y.partner_id === pr.id && y.kind === "parts" && isGenuineGrade(y.grade)))
    db.genuine_invoices.push({ id: newId("genuine_invoices"), partner_id: pr.id, product_id: x.id, quantity: 20,
      supplier_name: "عبداللطيف جميل (تجربة)", status: "approved", note: "" });
})();
// a job Saad got back yesterday, still inside the 3 days, so the objection button shows
(function sampleDelivered() {
  const u = db.users.find((x: Any) => x.phone === "+966500000099");
  const car = db.cars.find((c: Any) => c.user_id === u.id);
  const wr = db.partners.find((p: Any) => p.code === "WR-1001").id;
  const off = db.offers.find((o: Any) => o.partner_id === wr && byId("services", o.service_def_id).name === "تغيير زيت المحرك")
    ?? db.offers.find((o: Any) => o.partner_id === wr);
  const at = new Date(Date.now() - 86400000);
  db.orders.push({ id: newId("orders"), user_id: u.id, car_id: car.id, car_summary: carSummary(car), partner_id: wr, offer_id: off.id,
    product_id: null, title: byId("services", off.service_def_id).name, quantity: 1, delivery_option: "pickup", delivery_address: "",
    payment_method: "cash", payment_status: "paid", status: "delivered", labor_price: off.price, parts_price: 0, delivery_fee: 0,
    points_discount: 0, total: off.price, commission_rate: S.commission_workshop, loyalty_rate: S.loyalty_workshop, approval: "none",
    tow: false, tow_fee: 0, tow_address: "", duration_days: 1, confirmed_at: at.toISOString(), no_show: false, warranty_days: off.warranty_days,
    appointment_at: null, delivered_at: at.toISOString(), created_at: at.toISOString(), cancel_reason: "", points_awarded: true,
    customer_note: "", objection_until: new Date(at.getTime() + S.objection_days_workshop * 86400000).toISOString(),
    photos: { old_before: "", old_after: "", new_before: "", new_after: "" } });
})();

// ---------- routes ----------
type Ctx = { m: string; q: Any; b: Any; p: string[] };
type Handler = (c: Ctx) => any;
const routes: [string, string, Handler][] = [];
const on = (m: string, path: string, h: Handler) => routes.push([m, path, h]);

on("POST", "/auth/otp/request", () => ({ sent: true, expires_in: 300 }));
on("POST", "/auth/otp/verify", ({ b }) => {
  if (!/^\d{6}$/.test(b.code ?? "")) fail(400, "الرمز غلط");
  const digits = String(b.phone ?? "").replace(/\D/g, "").slice(-9);
  let w: Who;
  if (b.role === "partner") {
    const code = digits.endsWith("6") ? "PR-1001" : digits.endsWith("10") ? "TY-1001" : "WR-1001";
    w = { role: "partner", id: db.partners.find((p: Any) => p.code === code).id };
  } else {
    let u = db.users.find((x: Any) => x.phone === "+966" + digits);
    if (!u) { u = { id: newId("users"), name: (b.name ?? "").trim(), phone: "+966" + digits }; db.users.push(u); }
    w = { role: "customer", id: u.id };
  }
  const token = "demo-" + Math.random().toString(36).slice(2);
  tokens[token] = w;
  return { token, role: w!.role, profile: {} };
});
on("POST", "/auth/logout", () => ({ ok: true }));

on("GET", "/areas", () => db.areas.filter((a: Any) => a.active).map(({ id, name }: Any) => ({ id, name })));
on("GET", "/home", () => ({ tow: { fee: S.tow_fee, round_fee: S.tow_fee_round, hyd_fee: S.tow_fee_hyd,
  hyd_round_fee: S.tow_fee_hyd_round, max_km: S.tow_max_km }, sections: db.sections, promotions: [] }));
on("GET", "/categories", ({ q }) => db.categories.filter((c: Any) => (q.parent_id ? c.parent_id === Number(q.parent_id) : c.parent_id === null))
  .sort((a: Any, b: Any) => a.sort - b.sort).map(({ id, slug, name, icon }: Any) => ({ id, slug, name, icon })));
on("GET", "/services", ({ q }) => db.services.filter((s: Any) => (!q.category_id || s.category_id === Number(q.category_id)) && (!q.q || s.name.includes(q.q))));
function offers(q: Any) {
  const cats = q.category_id ? catAndKids(Number(q.category_id)) : null;
  const forCar = q.brand_id != null || q.model_id != null;
  const brandId = q.brand_id != null ? Number(q.brand_id) : q.model_id != null ? byId("models", q.model_id)?.brand_id : null;
  const modelId = q.model_id != null ? Number(q.model_id) : null;
  const group = brandGroup(brandId);
  const groups = new Map<string, Any[]>();
  for (const o of db.offers) {
    const p = byId("partners", o.partner_id), s = byId("services", o.service_def_id);
    if (!o.active || !p.active || p.kind !== "workshop" || (q.area_id && p.area_id !== Number(q.area_id))
      || (q.service_def_id && o.service_def_id !== Number(q.service_def_id)) || (cats && !cats.includes(s.category_id))) continue;
    const narrow = o.fits_model_id || o.fits_brand_id || o.fits_group || o.fits_cylinders != null || o.fits_fuel;
    const sc = forCar ? offerFit(o, brandId, modelId, group, q.cylinders != null ? Number(q.cylinders) : null, q.fuel) : narrow ? 1 : 0;
    if (sc === null) continue;
    const k = `${p.id}:${s.id}`;
    groups.set(k, [...(groups.get(k) ?? []), [sc, o]]);
  }
  const rows = [...groups.values()].map((variants) => {
    let o: Any, price: number, priceFrom = false;
    if (forCar) {
      o = variants.reduce((a, b) => (b[0] > a[0] || (b[0] === a[0] && b[1].id < a[1].id) ? b : a))[1];
      price = o.price;
    } else {
      const general = variants.filter((v) => v[0] === 0);
      o = general.length ? general[0][1] : variants.reduce((a, b) => (b[1].price < a[1].price ? b : a))[1];
      priceFrom = new Set(variants.map((v) => v[1].price)).size > 1 || !general.length;
      price = priceFrom ? Math.min(...variants.map((v) => v[1].price)) : o.price;
    }
    const s = byId("services", o.service_def_id);
    return { id: o.id, service_def_id: s.id, service_name: s.name, price, price_from: priceFrom, for_car: forCar,
      duration_days: o.duration_days, warranty_days: o.warranty_days, includes: o.includes || s.includes, excludes: o.excludes || s.excludes,
      provider: publicPartner(byId("partners", o.partner_id)) };
  });
  return sortRows(rows, q.sort).slice(0, Number(q.limit ?? 50));
}
on("GET", "/offers", ({ q }) => offers(q));
on("GET", "/offers/for-my-car", ({ q }) => {
  const uid = needCustomer();
  const car = byId("cars", q.car_id);
  if (!carOk(car, uid)) fail(404, "السيارة غير موجودة");
  return offers({ ...q, brand_id: car.brand_id, model_id: car.model_id, cylinders: car.cylinders, fuel: car.fuel });
});
// "المناسب لسيارتي" filters, as in catalog.products
function fitOk(x: Any, q: Any) {
  for (const [col, key] of [["fits_brand_id", "car_brand_id"], ["fits_model_id", "car_model_id"], ["fits_generation_id", "car_generation_id"]])
    if (q[key] != null && x[col] != null && x[col] !== Number(q[key])) return false;
  if (q.fit_only && String(q.fit_only) !== "false" && x.fits_brand_id == null && x.fits_model_id == null && x.fits_generation_id == null) return false;
  if (q.battery_group) {
    const ok = String(x.battery_group ?? "").toUpperCase() === String(q.battery_group).toUpperCase()
      || (!x.battery_group && q.car_battery_ah != null && x.battery_ah === Number(q.car_battery_ah));
    if (!ok) return false;
  } else if (q.car_battery_ah != null && x.battery_ah !== Number(q.car_battery_ah)) return false;
  if (q.tire_sizes) {
    const sizes = String(q.tire_sizes).toUpperCase().split(",").map((t) => t.trim().replace("ZR", "R"));
    if (!sizes.includes(`${x.tire_width}/${x.tire_aspect}R${x.tire_rim}`)) return false;
  }
  return true;
}
on("GET", "/products", ({ q }) => {
  const rows = db.products.filter((x: Any) => {
    const p = byId("partners", x.partner_id);
    const eq = (k: string) => q[k] === undefined || x[k] === (typeof x[k] === "number" ? Number(q[k]) : q[k]);
    return x.active && p.active && x.kind === q.kind && x.stock > 0 && (!q.area_id || p.area_id === Number(q.area_id))
      && (!q.brand || x.brand === q.brand) && (!q.q || x.name.includes(q.q) || x.part_number.includes(q.q))
      && ["tire_width", "tire_aspect", "tire_rim", "battery_ah", "viscosity"].every(eq)
      && fitOk(x, q);
  }).map((x: Any) => ({
    id: x.id, kind: x.kind, name: x.name, brand: x.brand, grade: shownGrade(x), part_number: x.part_number, price: x.price,
    warranty_days: x.warranty_days, tire_size: x.tire_width ? `${x.tire_width}/${x.tire_aspect}R${x.tire_rim}` : null,
    battery_ah: x.battery_ah, battery_group: x.battery_group ?? "", viscosity: x.viscosity, volume_l: x.volume_l, in_stock: x.stock > 0,
    provider: publicPartner(byId("partners", x.partner_id)), image_url: x.image_url,
  }));
  return sortRows(rows, q.sort).slice(0, 50);
});
on("GET", "/products/:id", ({ p }) => { const x = byId("products", Number(p[0])); return x?.active ? { id: x.id, price: x.price, in_stock: x.stock > 0 } : fail(404, "المنتج غير متاح"); });
on("GET", "/reference", () => db.reference);
on("GET", "/car-groups", () => db.car_groups);
on("GET", "/vehicles/brands", () => [...db.brands].sort((a: Any, b: Any) => a.sort - b.sort).map(({ id, name_ar, name_en, group }: Any) => ({ id, name_ar, name_en, group })));
on("GET", "/vehicles/models", ({ q }) => db.models.filter((m: Any) => m.brand_id === Number(q.brand_id))
  .sort((a: Any, b: Any) => a.name_en.localeCompare(b.name_en)).map(({ id, name_ar, name_en }: Any) => ({ id, name_ar, name_en })));
on("GET", "/vehicles/generations", ({ q }) => db.generations.filter((g: Any) => g.model_id === Number(q.model_id))
  .sort((a: Any, b: Any) => a.year_from - b.year_from).map((g: Any) => ({ id: g.id, year_from: g.year_from, year_to: g.year_to, label: `${g.year_from}-${g.year_to}` })));

// me
const carOut = (c: Any) => {
  const { id, brand_id, model_id, generation_id, year, cylinders, fuel, color, is_default } = c;
  return { label: carSummary(c), plate: c.plate ?? "", company: !!c.company_id, id, brand_id, model_id, generation_id, year, cylinders, fuel, color, is_default,
    listed: !!model_id, fit: carFit(c) };
};
on("GET", "/me", () => {
  const uid = needCustomer(), u = byId("users", uid), spend = annualSpend(uid);
  const susp = u.suspended_until && Date.parse(u.suspended_until) > Date.now() ? u.suspended_until : null;
  return { id: u.id, name: u.name, phone: u.phone, points: pointsBalance(uid), annual_spend: spend, ...tierFor(spend),
    suspended_until: susp, no_shows: db.orders.filter((o: Any) => o.user_id === uid && o.no_show).length,
    has_car: myCars(uid).length > 0, wallet: walletBalance(...walletOwner(uid)),
    company_invite: u.company_invite_id ? { company: byId("companies", u.company_invite_id).name, role: u.company_invite_role } : null,
    company: u.company_id ? { id: u.company_id, name: byId("companies", u.company_id).name, role: u.company_role, billing: byId("companies", u.company_id).billing } : null };
});
on("PATCH", "/me", ({ b }) => { byId("users", needCustomer()).name = String(b.name ?? "").trim(); return { ok: true }; });
on("DELETE", "/me", () => {
  const uid = needCustomer();
  if (db.orders.some((o: Any) => o.user_id === uid && ["pending_confirm", "confirmed", "in_progress"].includes(o.status)))
    fail(409, "عندك طلب مفتوح، أنهه أو ألغه قبل حذف الحساب");
  db.cars = db.cars.filter((c: Any) => c.user_id !== uid);
  Object.assign(byId("users", uid), { phone: null, name: "" });
  return { ok: true };
});
on("GET", "/me/cars", () => {
  const uid = needCustomer();
  return myCars(uid).sort((a: Any, b: Any) => Number(b.is_default) - Number(a.is_default) || a.id - b.id).map(carOut);
});
on("POST", "/me/cars", ({ b }) => {
  const uid = needCustomer();
  const unlisted = b.model_id == null;
  if (unlisted) {  // "سيارتي مو موجودة": typed in, waits for the admin to add it
    if (b.brand_id == null && String(b.custom_make ?? "").trim().length < 2) fail(422, "اكتب ماركة سيارتك");
    if (String(b.custom_model ?? "").trim().length < 1) fail(422, "اكتب موديل سيارتك");
    b.generation_id = null;
  } else {
    const m = byId("models", b.model_id);
    if (!m || m.brand_id !== Number(b.brand_id)) fail(422, "الموديل لا يتبع الماركة");
  }
  if (b.generation_id) {
    const g = byId("generations", b.generation_id);
    if (!g || g.model_id !== Number(b.model_id) || b.year < g.year_from || b.year > g.year_to) fail(422, "الجيل لا يطابق الموديل أو السنة");
  }
  const mine = myCars(uid);
  const def = !!b.is_default || mine.length === 0;
  if (def) mine.forEach((c: Any) => (c.is_default = false));
  const car = { id: newId("cars"), user_id: uid, company_id: userOf(uid).company_id ?? null, plate: String(b.plate ?? "").trim().slice(0, 20), brand_id: b.brand_id == null ? null : Number(b.brand_id), model_id: unlisted ? null : Number(b.model_id), generation_id: b.generation_id ?? null,
    custom_make: b.brand_id == null ? maskContacts(String(b.custom_make ?? "").trim()) : "", custom_model: unlisted ? maskContacts(String(b.custom_model ?? "").trim()) : "", battery_ah: null,
    year: Number(b.year), cylinders: Number(b.cylinders), fuel: b.fuel, color: b.color ?? "", is_default: def };
  db.cars.push(car);
  return carOut(car);
});
on("PUT", "/me/cars/:id/battery", ({ p, b }) => {
  const uid = needCustomer(), car = byId("cars", Number(p[0]));
  if (!carOk(car, uid)) fail(404, "السيارة غير موجودة");
  car.battery_ah = b.battery_ah == null ? null : Number(b.battery_ah);
  return { ok: true, fit: carFit(car) };
});
on("DELETE", "/me/cars/:id", ({ p }) => {
  const uid = needCustomer(), car = byId("cars", Number(p[0]));
  if (!carOk(car, uid)) fail(404, "السيارة غير موجودة");
  if (car.company_id && userOf(uid).company_role !== "manager") fail(403, "سيارات الشركة يحذفها المسؤول");
  db.cars = db.cars.filter((c: Any) => c !== car);
  const rest = myCars(uid);
  if (car.is_default && rest.length) rest[0].is_default = true;
  return { ok: true };
});
on("POST", "/me/cars/:id/default", ({ p }) => {
  const uid = needCustomer(), car = byId("cars", Number(p[0]));
  if (!carOk(car, uid)) fail(404, "السيارة غير موجودة");
  myCars(uid).forEach((c: Any) => (c.is_default = false));
  car.is_default = true;
  return carOut(car);
});
on("GET", "/me/points", () => {
  const uid = needCustomer(), spend = annualSpend(uid);
  return { balance: pointsBalance(uid), next_expiry: null, expire_days: 730,
    earn_rules: "نقطة عن كل ريال بالورش، ونقطة عن كل 2.5 ريال بالقطع والكفرات والبطاريات والزيوت", ...tierFor(spend), annual_spend: spend,
    log: db.points.filter((e: Any) => e.user_id === uid).reverse().map((e: Any) => ({ points: e.points, reason: e.reason, order_id: e.order_id, at: e.created_at })) };
});
on("GET", "/me/maintenance", () => maintenance(myCars(needCustomer())));
on("GET", "/me/wallet", () => {
  const uid = needCustomer(), [t, id] = walletOwner(uid);
  const { cash, gift } = walletParts(t, id);
  return { balance: r2(cash + gift), cash, gift, owner: t, pending_withdrawal: null, withdrawable: withdrawable(t, id),
    bonus: { base: t === "company" ? S.wallet_bonus_company : S.wallet_bonus, transfer: S.wallet_bonus_transfer, min: S.topup_bonus_min },
    entries: db.wallet.filter((e: Any) => e.owner_type === t && e.owner_id === id).reverse().slice(0, 100)
      .map((e: Any) => ({ amount: e.amount, kind: e.kind, bucket: e.bucket, note: e.note, order_id: e.order_id, at: e.created_at })),
    pending_topups: db.topups.filter((x: Any) => x.owner_type === t && x.owner_id === id && x.status === "pending")
      .map((x: Any) => ({ id: x.id, amount: x.amount, method: x.method, at: x.created_at })),
    note: "رصيدك قسمين: الكاش اللي شحنته تقدر تسحبه، وهدية ترباس تنصرف على الطلبات بس وتنصرف آخر شي. لو سحبت، تنشال هدية المبلغ المسحوب بس، وهدية اللي صرفته تبقى لك للطلبات." };
});
on("GET", "/me/wallet/withdraw-quote", ({ q }) => {
  const uid = needCustomer(), [t, id] = walletOwner(uid), r = withdrawalQuote(t, id, Number(q.amount));
  return { ok: r.ok, gift_lost: r.forfeit, clawback: r.clawback, gift_left: r.giftAfter, withdrawable: withdrawable(t, id) };
});
on("POST", "/me/wallet/withdraw-request", ({ b }) => {
  const uid = needCustomer(), [t, id] = walletOwner(uid);
  if (t === "company" && userOf(uid).company_role !== "manager") fail(403, "السحب من محفظة الشركة لمسؤول الشركة");
  const amount = r2(Number(b.amount)), q = withdrawalQuote(t, id, amount);
  if (!(amount > 0) || !q.ok)
    fail(422, `تقدر تسحب لين ${withdrawable(t, id)} ريال. الهدية ما تنسحب، واللي صرفته من الهدية فوق نصيبك ينخصم من الكاش`);
  // in the demo the withdrawal goes through at once; in the real app it's held, the admin sends the money, then confirms
  db.withdrawals.push({ owner_type: t, owner_id: id, amount, created_at: now() });
  const ref = db.withdrawals.length;
  db.wallet.push({ id: newId("wallet"), owner_type: t, owner_id: id, amount: -amount, kind: "withdraw", note: "سحب", order_id: null, bucket: "cash", ref_id: ref, created_at: now() });
  if (q.clawback > 0) db.wallet.push({ id: newId("wallet"), owner_type: t, owner_id: id, amount: -q.clawback, kind: "clawback", note: "هدية صرفتها فوق نصيبك", order_id: null, bucket: "cash", ref_id: ref, created_at: now() });
  if (q.forfeit > 0) walletAdd(t, id, -q.forfeit, "forfeit", "هدية المبلغ المسحوب", null, "gift");
  return { id: ref, gift_lost: q.forfeit, clawback: q.clawback, gift_left: q.giftAfter,
    how: `بالتجربة انسحب المبلغ مباشرة${q.forfeit > 0 ? `، وانشالت هدية المبلغ المسحوب (${q.forfeit} ريال)` : ""}${q.clawback > 0 ? `، وانخصم ${q.clawback} ريال مقابل هدية صرفتها فوق نصيبك` : ""}${q.giftAfter > 0 ? `. باقي لك ${q.giftAfter} ريال هدية للطلبات` : ""}. بالتطبيق الحقيقي نرجعه لنفس الحساب اللي حولت منه.` };
});
on("POST", "/me/wallet/topup-request", ({ b }) => {
  const uid = needCustomer(), [t, id] = walletOwner(uid);
  if (t === "company" && userOf(uid).company_role !== "manager") fail(403, "شحن محفظة الشركة لمسؤول الشركة");
  const amount = Number(b.amount), method = b.method ?? "transfer";
  if (!(amount >= 50 && amount <= 500000)) fail(422, "أقل شحن 50 ريال");
  if (["mada", "apple_pay", "stc_pay"].includes(method)) fail(409, "الشحن بمدى وApple Pay وSTC Pay يتفعّل بعد ربط مزود الدفع");
  // in the demo the money "arrives" at once so you can see the bonus; in the real app the admin confirms it first
  const rate = bonusRate(t, method, amount), bonus = r2(amount * rate);
  db.topups.push({ id: newId("topups"), owner_type: t, owner_id: id, amount, method, status: "confirmed", created_at: now() });
  walletAdd(t, id, amount, "topup", method === "sadad" ? "فاتورة سداد" : "تحويل بنكي");
  walletAdd(t, id, bonus, "bonus", `${Math.round(rate * 100)}%`, null, "gift");
  return { id: db.topups.length, method, bonus_rate: rate, bonus,
    how: `بالتجربة انضاف المبلغ مباشرة مع ${bonus} ريال هدية. بالتطبيق الحقيقي ${method === "sadad" ? "تطلع لك فاتورة سداد تدفعها من بنكك" : "تحوّل لحساب ترباس"} وأول ما يوصل المبلغ ينضاف.` };
});
// company dashboard
const member = () => { const uid = needCustomer(), c = companyOf(uid); return c ? { u: userOf(uid), c } : fail(404, "حسابك مو تابع لشركة"); };
const manager = () => { const m = member(); return m.u.company_role === "manager" ? m : fail(403, "هذي لمسؤول الشركة"); };
on("GET", "/company", () => {
  const { u, c } = member();
  const d = new Date(), month = new Date(d.getFullYear(), d.getMonth(), 1), year = new Date(d.getFullYear(), 0, 1);
  return { company: { id: c.id, name: c.name, billing: c.billing, approval_limit: c.approval_limit, monthly_budget: c.monthly_budget,
      annual_budget: c.annual_budget, auto_assign: c.auto_assign, credit_limit: c.credit_limit },
    me: { role: u.company_role }, spend: { month: companySpend(c.id, month), year: companySpend(c.id, year) },
    wallet: walletBalance("company", c.id), maintenance: maintenance(db.cars.filter((x: Any) => x.company_id === c.id)),
    pending_approvals: db.orders.filter((o: Any) => o.company_id === c.id && o.approval === "pending").reverse()
      .map((o: Any) => ({ order_id: o.id, title: o.title, total: o.total, car: o.car_summary, by: userOf(o.user_id).name || "موظف", at: o.created_at })),
    members: db.users.filter((x: Any) => x.company_id === c.id && x.phone).map((x: Any) => ({ id: x.id, name: x.name, phone: x.phone, role: x.company_role })),
    invites: u.company_role === "manager" ? db.users.filter((x: Any) => x.company_invite_id === c.id && x.phone)
      .map((x: Any) => ({ id: x.id, phone: x.phone, role: x.company_invite_role })) : [] };
});
on("PATCH", "/company", ({ b }) => {
  const { c } = manager();
  for (const k of ["approval_limit", "monthly_budget", "annual_budget", "auto_assign"]) if (b[k] != null) c[k] = b[k];
  return { ok: true };
});
on("POST", "/company/members", ({ b }) => {
  const { c } = manager();
  const digits = String(b.phone ?? "").replace(/\D/g, "").slice(-9);
  if (!/^5\d{8}$/.test(digits)) fail(422, "رقم الجوال غلط");
  let u = db.users.find((x: Any) => x.phone === "+966" + digits);
  if (u?.company_id && u.company_id !== c.id) fail(409, "هالرقم مربوط بشركة ثانية");
  const role = b.role === "manager" ? "manager" : "member";
  // someone who already uses Terbas gets a request and joins only if they accept
  if (u && !u.company_id) { Object.assign(u, { company_invite_id: c.id, company_invite_role: role }); return { id: u.id, invited: true }; }
  if (!u) { u = { id: newId("users"), name: String(b.name ?? "").trim(), phone: "+966" + digits }; db.users.push(u); }
  Object.assign(u, { company_id: c.id, company_role: role });
  return { id: u.id, invited: false };
});
on("DELETE", "/company/members/:id", ({ p }) => {
  const { c } = manager(), u = byId("users", Number(p[0]));
  if (u && u.company_invite_id === c.id) { Object.assign(u, { company_invite_id: null, company_invite_role: "" }); return { ok: true }; }
  if (!u || u.company_id !== c.id) fail(404, "غير موجود");
  if (u.company_role === "manager") fail(409, "ما تقدر تشيل المسؤول");
  Object.assign(u, { company_id: null, company_role: null });
  return { ok: true };
});
on("POST", "/me/company-invite/:a", ({ p }) => {
  const u = userOf(needCustomer());
  if (!u.company_invite_id) fail(404, "ما فيه دعوة تنتظر");
  if (p[0] === "accept") Object.assign(u, { company_id: u.company_invite_id, company_role: u.company_invite_role || "member" });
  Object.assign(u, { company_invite_id: null, company_invite_role: "" });
  return { ok: true };
});
on("POST", "/me/company/leave", () => {
  const { u, c } = member();
  if (u.company_role === "manager" && !db.users.some((x: Any) => x !== u && x.company_id === c.id && x.company_role === "manager"))
    fail(409, "أنت المسؤول الوحيد. عيّن مسؤول ثاني أول");
  Object.assign(u, { company_id: null, company_role: null });
  return { ok: true };
});
const pointValue = () => S.point_value;
const redemptionPoints = (reward: Any, labor: number) => Math.max(reward.points_cost, Math.ceil((labor * S.redemption_share) / pointValue() - 1e-9));
function rewardFor(sdId: number, brandId: number) {
  const rs = db.rewards.filter((r: Any) => r.active && r.service_def_id === sdId && (r.brand_id === null || r.brand_id === brandId));
  return rs.find((r: Any) => r.brand_id !== null) ?? rs[0];
}
on("GET", "/me/rewards", ({ q }) => {
  const uid = needCustomer(), car = byId("cars", q.car_id);
  if (!carOk(car, uid)) fail(404, "السيارة غير موجودة");
  const bal = pointsBalance(uid);
  const ids = [...new Set(db.rewards.map((r: Any) => r.service_def_id))] as number[];
  return ids.map((sid) => rewardFor(sid, car.brand_id)).filter(Boolean).map((r: Any) => ({
    reward_id: r.id, service_def_id: r.service_def_id, service_name: byId("services", r.service_def_id).name, points_cost: r.points_cost,
    points_per_sar: Math.round((S.redemption_share / pointValue()) * 10000) / 10000, balance: bal, affordable: bal >= r.points_cost,
    easy: db.easy_rewards.includes(byId("services", r.service_def_id).name) }))
    .sort((a: Any, b: Any) => Number(b.easy) - Number(a.easy));
});

// orders
on("POST", "/orders", ({ b }) => {
  const uid = needCustomer();
  if ((b.offer_id == null) === (b.product_id == null)) fail(422, "اختر خدمة أو منتج واحد");
  const opt = b.delivery_option ?? "pickup";
  if (b.offer_id && opt !== "pickup") fail(422, "التوصيل للمنتجات فقط");
  if (b.product_id && b.use_points) fail(422, "النقاط تُستبدل بخدمات أجرة اليد فقط");
  if (b.tow && b.product_id) fail(422, "السطحة للورش بس");
  if (b.tow && String(b.tow_address ?? "").trim().length < 5) fail(422, "اكتب وين السيارة عشان السطحة");
  if (opt !== "pickup" && String(b.delivery_address ?? "").trim().length < 5) fail(422, "اكتب عنوان التوصيل");
  const user = byId("users", uid);
  if (user.suspended_until && Date.parse(user.suspended_until) > Date.now())
    fail(403, `حسابك موقوف عن الطلبات لين ${user.suspended_until.slice(0, 10)} بسبب عدم الحضور أكثر من مرة. لو فيه خطأ كلم الدعم الفني من حسابك.`);
  const car = byId("cars", b.car_id);
  if (!carOk(car, uid)) fail(422, "سجّل سيارتك أول");
  if (db.orders.filter((o: Any) => o.user_id === uid && ["pending_confirm", "confirmed", "in_progress"].includes(o.status)).length >= 10)
    fail(429, "عندك طلبات مفتوحة كثير، أنهِ بعضها أول");
  const o: Any = { id: 0, user_id: uid, car_id: car.id, car_summary: carSummary(car), quantity: Number(b.quantity ?? 1), delivery_option: opt,
    payment_method: b.payment_method ?? "cash", appointment_at: b.appointment_at ?? null, labor_price: 0, parts_price: 0, delivery_fee: 0,
    points_discount: 0, warranty_days: 0, status: "pending_confirm", payment_status: "unpaid", delivered_at: null, created_at: now(),
    cancel_reason: "", points_awarded: false, offer_id: null, product_id: null,
    delivery_address: opt !== "pickup" ? maskContacts(String(b.delivery_address).trim()) : "",
    customer_note: maskContacts(String(b.note ?? "").trim()).slice(0, 500),
    company_id: user.company_id ?? null, approval: "none", tow: !!b.tow, tow_trip: b.tow ? b.tow_trip ?? "one_way" : "", tow_truck: b.tow ? b.tow_truck ?? "regular" : "",
    tow_fee: b.tow ? (S as Any)[towKey(b.tow_truck ?? "regular", b.tow_trip ?? "one_way")] : 0,
    tow_address: b.tow ? maskContacts(String(b.tow_address).trim()) : "" };
  const company = o.company_id ? byId("companies", o.company_id) : null;
  if (company) o.payment_method = "company";
  else if (o.payment_method === "company") fail(422, "طريقة الدفع غير متاحة");
  let redemption: Any | null = null;
  let partner: Any;
  if (b.offer_id) {
    const picked = byId("offers", b.offer_id);
    partner = picked && byId("partners", picked.partner_id);
    if (!picked || !picked.active || !partner?.active) fail(404, "العرض غير متاح");
    const off = bestOfferForCar(partner.id, picked.service_def_id, car) ?? fail(422, "هالورشة ما تقدم هالخدمة لسيارتك");
    const sd = byId("services", off.service_def_id);
    Object.assign(o, { partner_id: partner.id, offer_id: off.id, title: sd.name, labor_price: off.price, warranty_days: off.warranty_days,
      quantity: 1, duration_days: off.duration_days });
    if (b.use_points) {
      const reward = rewardFor(sd.id, car.brand_id);
      if (!reward) fail(422, "هذي الخدمة ما تُستبدل بالنقاط");
      const cost = redemptionPoints(reward, off.price);
      if (pointsBalance(uid) < cost) fail(422, `تحتاج ${cost} نقطة لهالخدمة`);
      o.points_discount = off.price;
      redemption = { reward, payout: off.price * S.redemption_share, cost };
    }
  } else {
    const pr = byId("products", b.product_id);
    partner = pr && byId("partners", pr.partner_id);
    if (!pr || !pr.active || !partner?.active) fail(404, "المنتج غير متاح");
    if (pr.stock < o.quantity) fail(409, "الكمية غير متوفرة");
    pr.stock -= o.quantity;
    Object.assign(o, { partner_id: partner.id, product_id: pr.id, title: pr.name, parts_price: Math.round(pr.price * o.quantity * 100) / 100,
      warranty_days: pr.warranty_days, delivery_fee: { pickup: 0, to_workshop: S.fee_to_workshop, to_customer: S.fee_to_customer }[opt as "pickup"] });
  }
  if (partner.kind === "workshop") { o.commission_rate = S.commission_workshop; o.loyalty_rate = S.loyalty_workshop; }
  else {
    const sold = byId("products", o.product_id);
    // by what is sold, not who sells it; a part is genuine only while an approved dealer invoice covers it
    o.genuine = sold.kind === "parts" && genuineLeft(sold) >= o.quantity;
    const low = sold.kind !== "parts" || o.genuine;
    o.commission_rate = low ? S.commission_genuine : S.commission_parts_commercial;
    o.loyalty_rate = S.loyalty_shop;
  }
  o.no_show = false; o.confirmed_at = null;
  recompute(o);
  if (company && user.company_role !== "manager") {
    const d = new Date(), month = new Date(d.getFullYear(), d.getMonth(), 1);
    const overBudget = company.monthly_budget && companySpend(company.id, month) + o.total > company.monthly_budget;
    if (o.total > company.approval_limit || overBudget) o.approval = "pending";
  }
  o.id = newId("orders");
  if (["wallet", "company"].includes(o.payment_method)) walletCharge(uid, o.total, o.id, o.title);
  db.orders.push(o);
  if (redemption) {
    db.points.push({ id: newId("points"), user_id: uid, points: -redemption.cost, reason: "استبدال نقاط", order_id: o.id, created_at: now() });
    db.redemptions.push({ id: newId("redemptions"), order_id: o.id, points: redemption.cost, platform_payout: Math.round(redemption.payout * 100) / 100 });
  }
  return orderView(o, "customer");
});
const visible = (o: Any) => who!.role === "customer"
  ? (userOf(who!.id)?.company_id ? o.company_id === userOf(who!.id).company_id : o.user_id === who!.id)
  : o.partner_id === who!.id && !["pending", "rejected"].includes(o.approval);
on("GET", "/orders", () => {
  if (!who) fail(401, "سجّل دخولك");
  return db.orders.filter((o: Any) => visible(o))
    .sort((a: Any, b: Any) => b.id - a.id).map((o: Any) => orderView(o, who!.role));
});
on("GET", "/orders/conversations", () => {
  if (!who) fail(401, "سجّل دخولك");
  const rows = db.orders.filter((o: Any) => visible(o)).map((o: Any) => {
    const ms = db.messages.filter((m: Any) => m.order_id === o.id);
    const last = ms[ms.length - 1];
    const u = byId("users", o.user_id);
    return { order_id: o.id, title: o.title, status: o.status,
      with: who!.role === "customer" ? byId("partners", o.partner_id).code : (u?.name ? u.name.split(" ")[0] : "عميل"),
      last_message: last?.body ?? "", last_from: last?.sender_role ?? null, last_at: last?.created_at ?? o.created_at, has_messages: !!last };
  });
  return rows.sort((a: Any, b: Any) => Number(b.has_messages) - Number(a.has_messages) || b.last_at.localeCompare(a.last_at) || b.order_id - a.order_id);
});
on("POST", "/orders/:id/approval/:d", ({ p }) => {
  const { c } = manager();
  const o = byId("orders", Number(p[0]));
  if (!o || o.company_id !== c.id) fail(404, "الطلب غير موجود");
  if (o.approval !== "pending") fail(409, "هالطلب ما ينتظر موافقة");
  if (p[1] === "approve") o.approval = "approved";
  else { Object.assign(o, { approval: "rejected", status: "cancelled", cancel_reason: "رفضه مسؤول الشركة" }); walletRefund(o); }
  return orderView(o, "customer");
});
on("POST", "/orders/:id/objection", ({ p, b }) => {
  needCustomer();
  const o = loadOrder(Number(p[0]));
  if (db.objections.some((x: Any) => x.order_id === o.id)) fail(409, "اعترضت على هالطلب من قبل");
  if (o.payment_status !== "paid" || !windowOpen(o)) fail(409, "مدة الاعتراض خلصت. لو فيه مشكلة بالشغل، الضمان يغطيك، كلم الدعم الفني");
  const reason = maskContacts(String(b.reason ?? "").trim()).slice(0, 500);
  if (reason.length < 5) fail(422, "اكتب المشكلة");
  db.objections.push({ id: newId("objections"), order_id: o.id, partner_id: o.partner_id, reason, status: "open", note: "" });
  return orderView(o, "customer");
});
on("GET", "/orders/:id", ({ p }) => orderView(loadOrder(Number(p[0])), who!.role));
const steps: Record<string, [string[], string]> = {
  confirm: [["pending_confirm"], "confirmed"], start: [["confirmed"], "in_progress"], deliver: [["confirmed", "in_progress"], "delivered"],
};
for (const action of Object.keys(steps))
  on("POST", `/orders/:id/${action}`, ({ p, b }) => {
    needPartner();
    const o = loadOrder(Number(p[0]));
    const [from, to] = steps[action];
    if (!from.includes(o.status)) fail(409, "ما يمديك تسوي هالخطوة الحين");
    if (to === "delivered" && needsPhotos(o) && PHOTO_KINDS.some((k) => !(o.photos ?? {})[k])) fail(409, "صوّر القطعة القديمة والجديدة (4 صور) قبل التسليم");
    o.status = to;
    if (action === "confirm") { o.confirmed_at = now(); if (b?.appointment_at) o.appointment_at = b.appointment_at; }
    if (to === "delivered") { o.delivered_at = now();
      o.objection_until = new Date(Date.now() + (o.product_id ? S.objection_days_shop : S.objection_days_workshop) * 86400000).toISOString(); if (["wallet", "company"].includes(o.payment_method)) o.payment_status = "paid"; awardPoints(o); }
    return orderView(o, "partner");
  });
on("POST", "/orders/:id/cash-received", ({ p }) => {
  needPartner();
  const o = loadOrder(Number(p[0]));
  if (o.payment_method !== "cash" || o.status === "cancelled") fail(409, "هذا الطلب ما يندفع كاش");
  o.payment_status = "paid";
  awardPoints(o);
  return orderView(o, "partner");
});
on("POST", "/orders/:id/cancel", ({ p, b }) => {
  const o = loadOrder(Number(p[0]));
  if (who!.role === "partner" && o.status !== "pending_confirm") fail(409, "بعد ما قبلت الطلب ما تقدر تلغيه بنفسك. ارفع طلب إلغاء وفريق ترباس يراجعه");
  if (!["pending_confirm", "confirmed"].includes(o.status)) fail(409, "ما يمديك تلغي بعد ما بدأ الشغل، كلم الورشة بالمحادثة");
  Object.assign(o, { status: "cancelled", cancel_reason: String(b?.reason ?? "").trim() });
  walletRefund(o);
  if (o.product_id) byId("products", o.product_id).stock += o.quantity;
  const red = db.redemptions.find((r: Any) => r.order_id === o.id);
  if (red) db.points.push({ id: newId("points"), user_id: o.user_id, points: red.points, reason: "إرجاع نقاط طلب ملغي", order_id: o.id, created_at: now() });
  return orderView(o, who!.role);
});
on("POST", "/orders/:id/cancel-request", ({ p, b }) => {
  needPartner();
  const o = loadOrder(Number(p[0]));
  if (!["confirmed", "in_progress"].includes(o.status)) fail(409, "الطلب مو بحالة تحتاج طلب إلغاء");
  if (db.cancel_requests.some((r: Any) => r.order_id === o.id && r.status === "pending")) fail(409, "فيه طلب إلغاء ينتظر المراجعة");
  if (String(b.reason ?? "").trim().length < 5) fail(422, "اكتب السبب");
  db.cancel_requests.push({ id: newId("cancel_requests"), order_id: o.id, partner_id: o.partner_id, reason: maskContacts(b.reason.trim()), status: "pending" });
  return orderView(o, "partner");
});
on("POST", "/orders/:id/no-show", ({ p }) => {
  needPartner();
  const o = loadOrder(Number(p[0]));
  if (o.status !== "confirmed") fail(409, "عدم الحضور يكون لطلب مقبول وما بدأ شغله");
  Object.assign(o, { status: "cancelled", no_show: true, cancel_reason: "العميل ما حضر", updated_at: now() });
  walletRefund(o);
  const red = db.redemptions.find((r: Any) => r.order_id === o.id);
  if (red) db.points.push({ id: newId("points"), user_id: o.user_id, points: red.points, reason: "إرجاع نقاط طلب ملغي", order_id: o.id, created_at: now() });
  const u = byId("users", o.user_id);
  if (db.orders.filter((x: Any) => x.user_id === u.id && x.no_show).length >= S.no_show_limit)
    u.suspended_until = new Date(Date.now() + S.no_show_suspend_days * 864e5).toISOString();
  return orderView(o, "partner");
});
on("GET", "/orders/:id/invoice", ({ p }) => {
  const o = loadOrder(Number(p[0]));
  if (o.status !== "delivered" || o.payment_status !== "paid") fail(404, "الفاتورة تطلع بعد التسليم والدفع");
  if (!o.invoice) {
    const pt = byId("partners", o.partner_id);
    const seq = db.orders.filter((x: Any) => x.invoice && x.partner_id === pt.id).length + 1;
    const addons = db.addons.filter((a: Any) => a.order_id === o.id && a.status === "accepted");
    const lx = addons.filter((a: Any) => a.kind === "labor").reduce((s: number, a: Any) => s + a.price, 0);
    const px = addons.filter((a: Any) => a.kind === "parts").reduce((s: number, a: Any) => s + a.price, 0);
    const lines: Any[] = [];
    if (o.offer_id) lines.push({ title: `أجرة يد: ${o.title}`, qty: 1, amount: o.labor_price - lx });
    if (o.product_id) lines.push({ title: o.title, qty: o.quantity, amount: o.parts_price - px });
    for (const a of addons) lines.push({ title: (a.kind === "parts" ? "قطعة: " : "شغل إضافي: ") + a.title, qty: 1, amount: a.price });
    if (o.delivery_fee) lines.push({ title: "توصيل", qty: 1, amount: o.delivery_fee });
    if (o.tow_fee) lines.push({ title: `${o.tow_truck === "hydraulic" ? "سطحة هيدروليك" : "سطحة"} ${o.tow_trip === "one_way" ? "روحة" : "روحة ورجعة"}`, qty: 1, amount: o.tow_fee });
    if (o.points_discount) lines.push({ title: "خصم نقاط الولاء", qty: 1, amount: -o.points_discount });
    const taxed = !!pt.vat_number, total = o.total, vat = taxed ? Math.round((total * 15 / 115) * 100) / 100 : 0;
    const when = new Date().toISOString().replace(/\.\d+Z$/, "Z");
    o.invoice = { number: `${pt.code}-${String(seq).padStart(6, "0")}`, kind: taxed ? "simplified_tax" : "receipt",
      title: taxed ? "فاتورة ضريبية مبسطة" : "إيصال", seller_name: pt.legal_name, seller_vat: pt.vat_number ?? "", seller_cr: pt.cr_number ?? "",
      issued_at: when, order_id: o.id, car: o.car_summary, payment_method: o.payment_method, lines,
      total_excl_vat: Math.round((total - vat) * 100) / 100, vat_rate: taxed ? 0.15 : 0, vat_amount: vat, total,
      qr: taxed ? zatcaQr(pt.legal_name, pt.vat_number, when, total, vat) : "", platform: "صادرة عبر منصة ترباس نيابة عن البائع" };
  }
  return o.invoice;
});
function zatcaQr(seller: string, vatNo: string, when: string, total: number, vat: number) {
  const enc = new TextEncoder();
  const bytes: number[] = [];
  [seller, vatNo, when, total.toFixed(2), vat.toFixed(2)].forEach((v, i) => { const b = enc.encode(v); bytes.push(i + 1, b.length, ...b); });
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin);
}
const msgOut = (m: Any) => ({ id: m.id, from: m.sender_role, body: m.body, at: m.created_at });
on("GET", "/orders/:id/messages", ({ p }) => {
  const o = loadOrder(Number(p[0]));
  return db.messages.filter((m: Any) => m.order_id === o.id).map(msgOut);
});
on("POST", "/orders/:id/messages", ({ p, b }) => {
  const o = loadOrder(Number(p[0]));
  if (o.status === "cancelled") fail(409, "الطلب ملغي");
  const text = String(b.body ?? "").trim();
  if (!text) fail(422, "اكتب رسالة");
  const m = { id: newId("messages"), order_id: o.id, sender_role: who!.role, body: maskContacts(text).slice(0, 1000), created_at: now() };
  db.messages.push(m);
  return msgOut(m);
});
on("POST", "/orders/:id/review", ({ p, b }) => {
  needCustomer();
  const o = loadOrder(Number(p[0]));
  if (o.status !== "delivered" || o.payment_status !== "paid") fail(409, "التقييم يفتح بعد الدفع والتسليم");
  if (db.reviews.some((r: Any) => r.order_id === o.id)) fail(409, "قيّمت هذا الطلب من قبل");
  db.reviews.push({ id: newId("reviews"), order_id: o.id, partner_id: o.partner_id, dealing: b.dealing, quality: b.quality, timeliness: b.timeliness, comment: maskContacts(b.comment ?? "") });
  return { ok: true };
});
on("POST", "/orders/:id/warranty-review", () => fail(409, "تقييم الضمان يفتح بعد ما تخلص مدة الضمان"));
on("POST", "/orders/:id/report", ({ p, b }) => {
  loadOrder(Number(p[0]));
  if (String(b.reason ?? "").trim().length < 3) fail(422, "اكتب السبب");
  return { ok: true };
});
on("POST", "/orders/:id/addons", ({ p, b }) => {
  needPartner();
  const o = loadOrder(Number(p[0]));
  if (!["confirmed", "in_progress"].includes(o.status) || o.payment_status !== "unpaid") fail(409, "الإضافة تكون قبل التسليم والدفع");
  if (db.addons.filter((a: Any) => a.order_id === o.id && a.status === "pending").length >= 5) fail(429, "فيه إضافات تنتظر رد العميل");
  if (String(b.title ?? "").trim().length < 2 || !(Number(b.price) > 0)) fail(422, "اكتب الإضافة وسعرها");
  db.addons.push({ id: newId("addons"), order_id: o.id, kind: b.kind, title: maskContacts(b.title.trim()), price: Math.round(Number(b.price) * 100) / 100,
    reason: maskContacts(String(b.reason ?? "").trim()), status: "pending" });
  return orderView(o, "partner");
});
on("POST", "/orders/:id/addons/:aid/:decision", ({ p }) => {
  needCustomer();
  const o = loadOrder(Number(p[0]));
  const a = byId("addons", Number(p[1]));
  if (!a || a.order_id !== o.id) fail(404, "غير موجود");
  if (a.status !== "pending" || o.status === "cancelled" || o.payment_status !== "unpaid") fail(409, "ما يمديك تغير هالإضافة الحين");
  if (p[2] === "accept" && o.company_id && userOf(who!.id).company_role !== "manager"
    && o.total + a.price > byId("companies", o.company_id).approval_limit) fail(403, "الإضافة تتعدى حد الموافقة، مسؤول الشركة يوافق عليها");
  if (p[2] === "accept" && ["wallet", "company"].includes(o.payment_method)) walletCharge(who!.id, a.price, o.id, "إضافة: " + a.title);
  a.status = p[2] === "accept" ? "accepted" : "rejected";
  if (a.status === "accepted") {
    if (a.kind === "labor") o.labor_price += a.price; else o.parts_price += a.price;
    recompute(o);
  }
  return orderView(o, "customer");
});
on("POST", "/orders/:id/pay", () => fail(409, "الدفع الإلكتروني غير مفعل في نسخة التجربة"));
on("POST", "/push-token", () => ({ ok: true }));

// support: in the demo the team answers once so the conversation shows how it works
db.support = [];
on("GET", "/support", () => {
  if (!who) fail(401, "سجّل دخولك");
  return { welcome: "هلا فيك بالدعم الفني لترباس. اكتب مشكلتك أو سؤالك ونرد عليك بأقرب وقت.",
    messages: db.support.filter((m: Any) => m.role === who!.role && m.subject_id === who!.id).map(({ id, from, body, at }: Any) => ({ id, from, body, at })) };
});
on("POST", "/support", ({ b }) => {
  if (!who) fail(401, "سجّل دخولك");
  const body = String(b.body ?? "").trim();
  if (!body) fail(422, "اكتب رسالتك");
  const mine = db.support.filter((m: Any) => m.role === who!.role && m.subject_id === who!.id);
  const m = { id: newId("support"), role: who!.role, subject_id: who!.id, from: "me", body, at: now() };
  db.support.push(m);
  if (!mine.some((x: Any) => x.from === "support"))
    db.support.push({ id: newId("support"), role: who!.role, subject_id: who!.id, from: "support", at: now(),
      body: "وصلتنا رسالتك، وفريق ترباس بيراجعها ويرد عليك هنا. (هذا رد تجريبي)" });
  return { id: m.id, from: "me", body, at: m.at };
});

// partner
const me = () => byId("partners", needPartner());
on("GET", "/partner/me", () => {
  const pt = me();
  return { id: pt.id, code: pt.code, name: pt.legal_name, kind: pt.kind, area_id: pt.area_id, google_rating: pt.google_rating, ...ratings(pt.id) };
});
on("GET", "/partner/stats", () => {
  const pid = needPartner();
  const orders = db.orders.filter((o: Any) => o.partner_id === pid);
  const done = orders.filter((o: Any) => o.status === "delivered" && o.payment_status === "paid");
  const sales = done.reduce((s: number, o: Any) => s + partnerBase(o), 0);
  const commission = done.reduce((s: number, o: Any) => s + partnerBase(o) * o.commission_rate, 0);
  const loyalty = done.reduce((s: number, o: Any) => s + partnerBase(o) * (o.loyalty_rate ?? 0), 0);
  const payouts = db.redemptions.filter((r: Any) => orders.some((o: Any) => o.id === r.order_id && o.status === "delivered")).reduce((s: number, r: Any) => s + r.platform_payout, 0);
  const count = (st: string) => orders.filter((o: Any) => o.status === st).length;
  const r2 = (n: number) => Math.round(n * 100) / 100;
  return { new: count("pending_confirm"), confirmed: count("confirmed"), in_progress: count("in_progress"), delivered: count("delivered"),
    cancelled: count("cancelled"), sales: r2(sales), commission: r2(commission), loyalty: r2(loyalty), points_payouts_from_terbas: r2(payouts),
    net: r2(sales - commission - loyalty + payouts) };
});
function statement(pid: number) {
  const r2 = (n: number) => Math.round(n * 100) / 100;
  let toP = 0, fromP = 0, held = 0;
  const lines = db.orders.filter((o: Any) => o.partner_id === pid && ["delivered", "refunded"].includes(o.status)
      && !(o.status === "delivered" && o.payment_status !== "paid"))
    .sort((a: Any, b: Any) => String(b.delivered_at).localeCompare(String(a.delivered_at))).map((o: Any) => {
      const base = partnerBase(o), commission = r2(base * o.commission_rate), loyalty = r2(base * (o.loyalty_rate ?? 0));
      const payout = db.redemptions.find((x: Any) => x.order_id === o.id)?.platform_payout ?? 0;
      const cash = o.payment_method === "cash";
      const objOpen = db.objections.some((x: Any) => x.order_id === o.id && x.status === "open");
      const [to, from] = o.status === "refunded" ? [0, cash ? o.total : 0] : cash ? [payout, r2(commission + loyalty + (o.tow_fee ?? 0))] : [r2(base - commission - loyalty + payout), 0];
      const isHeld = o.status === "delivered" && (objOpen || windowOpen(o));
      if (isHeld) held = r2(held + to - from); else { toP = r2(toP + to); fromP = r2(fromP + from); }
      return { order_id: o.id, title: o.title, total: o.total, tow_fee: o.tow_fee ?? 0, status: o.status, paid_to: cash ? "partner" : "terbas",
        commission, loyalty, points_payout: payout, net: r2(to - from), held: isHeld, objection_open: objOpen,
        release_at: isHeld ? o.objection_until : null, delivered_at: o.delivered_at };
    });
  const st = db.settlements.filter((x: Any) => x.partner_id === pid);
  const paid = r2(st.filter((x: Any) => x.amount > 0).reduce((a: number, x: Any) => a + x.amount, 0));
  const got = r2(-st.filter((x: Any) => x.amount < 0).reduce((a: number, x: Any) => a + x.amount, 0));
  return { due_to_partner: toP, due_from_partner: fromP, held, paid_to_partner: paid, received_from_partner: got, penalties: 0, penalty_cases: [],
    balance: r2(toP - fromP - paid + got), lines, settlements: st.map((x: Any) => ({ amount: x.amount, note: x.note, at: x.at })) };
}
on("GET", "/partner/payouts", () => statement(needPartner()));
const TERMS = [
  "ما أبيع قطعة على إنها أصلية إلا إذا عندي فاتورة شرائها من الوكيل أو موزع معتمد، وأرفعها لترباس.",
  "اللي يزيد عن كمية الفاتورة ينعرض تجاري بعمولة التجاري.",
  "ترباس تقدر تشتري من محلي كعميل عادي وتفحص القطعة عند الوكيل.",
  "لو ثبت إني بعت قطعة تجارية أو مقلدة على إنها أصلية: أرجّع للعميل فلوسه كاملة، وتوقف ترباس حسابي، وأدفع غرامة 10,000 ريال عن كل حالة، تنخصم من مستحقاتي عند ترباس والباقي دين علي.",
];
on("GET", "/partner/genuine", () => {
  const pt = me();
  return { terms: TERMS, accepted_at: pt.genuine_terms_at ?? null,
    products: db.products.filter((x: Any) => x.partner_id === pt.id && x.kind === "parts").map((x: Any) => ({ id: x.id, name: x.name,
      part_number: x.part_number, listed_genuine: isGenuineGrade(x.grade), genuine_left: genuineLeft(x) })),
    invoices: db.genuine_invoices.filter((i: Any) => i.partner_id === pt.id).reverse() };
});
on("POST", "/partner/genuine/terms", () => {
  const pt = me();
  if (pt.kind === "workshop") fail(403, "هذي للمحلات");
  pt.genuine_terms_at = pt.genuine_terms_at ?? now();
  return { accepted_at: pt.genuine_terms_at };
});
on("GET", "/partner/offers", () => {
  const pid = needPartner();
  return db.offers.filter((o: Any) => o.partner_id === pid).map((o: Any) => ({ id: o.id, service_def_id: o.service_def_id,
    service_name: byId("services", o.service_def_id).name, price: o.price, duration_days: o.duration_days, warranty_days: o.warranty_days,
    includes: o.includes, excludes: o.excludes, active: o.active }));
});
on("POST", "/partner/offers", ({ b }) => {
  if (me().kind !== "workshop") fail(403, "الخدمات للورش فقط");
  if (!byId("services", b.service_def_id)) fail(422, "الخدمة غير موجودة");
  const o = { includes: "", excludes: "", fits_brand_id: null, fits_cylinders: null, fits_fuel: null, duration_days: 1, warranty_days: 30, active: true,
    ...b, id: newId("offers"), partner_id: needPartner() };
  db.offers.push(o);
  return { id: o.id };
});
const ownOffer = (id: number) => { const o = byId("offers", id); return o && o.partner_id === needPartner() ? o : fail(404, "غير موجود"); };
on("PUT", "/partner/offers/:id", ({ p, b }) => { Object.assign(ownOffer(Number(p[0])), b); return { ok: true }; });
on("DELETE", "/partner/offers/:id", ({ p }) => { ownOffer(Number(p[0])).active = false; return { ok: true }; });
function scopeOf(q: Any) {
  const sc = { fits_group: q.group ?? null, fits_brand_id: q.brand_id != null ? Number(q.brand_id) : null, fits_model_id: q.model_id != null ? Number(q.model_id) : null };
  if ([sc.fits_group, sc.fits_brand_id, sc.fits_model_id].filter((x) => x !== null).length > 1) fail(422, "اختر نوع واحد: مجموعة أو ماركة أو موديل");
  return sc;
}
const inScope = (o: Any, sc: Any) => (o.fits_group ?? null) === sc.fits_group && (o.fits_brand_id ?? null) === sc.fits_brand_id
  && (o.fits_model_id ?? null) === sc.fits_model_id && o.fits_cylinders == null && !o.fits_fuel;
on("GET", "/partner/price-board", ({ q }) => {
  if (me().kind !== "workshop") fail(403, "الخدمات للورش فقط");
  const sc = scopeOf(q), all = scopeOf({});
  const cats = catAndKids(Number(q.category_id));
  const find = (sid: number, s2: Any) => db.offers.find((o: Any) => o.partner_id === who!.id && o.service_def_id === sid && o.active && inScope(o, s2));
  return db.services.filter((s: Any) => cats.includes(s.category_id)).map((s: Any) => {
    const o = find(s.id, sc), g = find(s.id, all);
    return { service_def_id: s.id, name: s.name, price: o?.price ?? null, duration_days: o?.duration_days ?? null,
      warranty_days: o?.warranty_days ?? null, general_price: g?.price ?? null };
  });
});
on("POST", "/partner/offers/bulk", ({ b }) => {
  if (me().kind !== "workshop") fail(403, "الخدمات للورش فقط");
  const sc = scopeOf(b);
  let saved = 0, stopped = 0;
  for (const r of b.rows ?? []) {
    let o = db.offers.find((x: Any) => x.partner_id === who!.id && x.service_def_id === r.service_def_id && inScope(x, sc));
    if (r.price === null || r.price === undefined) {
      if (o?.active) { o.active = false; stopped++; }
      continue;
    }
    if (!o) {
      o = { id: newId("offers"), partner_id: who!.id, service_def_id: r.service_def_id, includes: "", excludes: "", fits_cylinders: null, fits_fuel: null, ...sc };
      db.offers.push(o);
    }
    Object.assign(o, { price: Number(r.price), duration_days: b.duration_days ?? 1, warranty_days: b.warranty_days ?? 30, active: true });
    saved++;
  }
  return { saved, stopped };
});
const ownProduct = (id: number) => { const x = byId("products", id); return x && x.partner_id === needPartner() ? x : fail(404, "غير موجود"); };
on("GET", "/partner/products", () => {
  const pid = needPartner();
  return db.products.filter((x: Any) => x.partner_id === pid).map((x: Any) => ({ id: x.id, kind: x.kind, name: x.name, brand: x.brand, price: x.price,
    stock: x.stock, active: x.active, image_url: x.image_url }));
});
on("POST", "/partner/products", ({ b }) => {
  if (me().kind === "workshop") fail(403, "المنتجات للمحلات فقط");
  if (!String(b.name ?? "").trim()) fail(422, "اكتب اسم المنتج");
  const x = { grade: "", part_number: "", brand: "", warranty_days: 0, fits_brand_id: null, fits_model_id: null, fits_generation_id: null, stock: 0,
    active: true, image_url: null, ...b, id: newId("products"), partner_id: needPartner() };
  db.products.push(x);
  return { id: x.id };
});
on("PATCH", "/partner/products/bulk", ({ b }) => {
  const rows = (b.rows ?? []).map((r: Any) => [ownProduct(r.id), r]);
  for (const [x, r] of rows) for (const k of ["price", "stock", "active"]) if (r[k] !== undefined && r[k] !== null) x[k] = r[k];
  return { updated: rows.length };
});
on("GET", "/partner/products/:id", ({ p }) => { const { partner_id, ...rest } = ownProduct(Number(p[0])); return rest; });
on("PUT", "/partner/products/:id", ({ p, b }) => { Object.assign(ownProduct(Number(p[0])), b); return { ok: true }; });
on("DELETE", "/partner/products/:id", ({ p }) => { ownProduct(Number(p[0])).active = false; return { ok: true }; });
on("POST", "/partner/products/:id/duplicate", ({ p }) => {
  const x = ownProduct(Number(p[0]));
  const y = { ...x, id: newId("products"), stock: 0, image_url: null };
  db.products.push(y);
  return { id: y.id };
});
export function demoImage(path: string, uri: string, fields: Record<string, string> = {}) {
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "partner" && parts[1] === "genuine") { // /partner/genuine/invoices
    const pt = me();
    if (!pt.genuine_terms_at) fail(409, "وافق على شروط القطع الأصلية أول");
    const x = ownProduct(Number(fields.product_id));
    if (x.kind !== "parts") fail(422, "فاتورة الوكيل للقطع");
    const quantity = Number(fields.quantity);
    if (!(quantity >= 1)) fail(422, "اكتب الكمية");
    // in the demo the invoice is approved at once so you can see the part turn genuine; in the real app the admin checks it first
    db.genuine_invoices.push({ id: newId("genuine_invoices"), partner_id: pt.id, product_id: x.id, quantity,
      supplier_name: String(fields.supplier_name ?? "").slice(0, 120), status: "approved", note: "اعتمادها تلقائي بالتجربة" });
    return { image_url: uri };
  }
  if (parts[0] === "orders") { // /orders/{id}/photos/{kind}
    needPartner();
    const o = loadOrder(Number(parts[1]));
    if (!["confirmed", "in_progress", "delivered"].includes(o.status)) fail(409, "الصور تكون لطلب مقبول");
    o.photos = { ...(o.photos ?? {}), [parts[3]]: uri };
    return { image_url: uri };
  }
  ownProduct(Number(parts[2])).image_url = uri;
  return { image_url: uri };
}

// ---------- entry ----------
export function setDemoToken(t: string | null) { who = t ? tokens[t] ?? null : null; }

export async function demoApi(method: string, path: string, query: Any = {}, body: Any = {}) {
  await new Promise((r) => setTimeout(r, 120)); // feel like a network call
  const parts = path.split("?")[0].split("/").filter(Boolean);
  for (const [m, pattern, h] of routes) {
    if (m !== method) continue;
    const pp = pattern.split("/").filter(Boolean);
    if (pp.length !== parts.length) continue;
    const params: string[] = [];
    if (pp.every((seg, i) => (seg.startsWith(":") ? (params.push(decodeURIComponent(parts[i])), true) : seg === parts[i])))
      return JSON.parse(JSON.stringify(h({ m, q: query, b: body ?? {}, p: params })));
  }
  return fail(404, "غير موجود");
}
