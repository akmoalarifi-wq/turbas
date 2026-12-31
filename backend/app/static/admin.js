"use strict";
// All text goes in with textContent: nothing from the API is ever parsed as HTML.
const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem("terbas_admin") || "";

async function api(path, opts = {}) {
  const res = await fetch("/api/v1" + path, {
    method: opts.method || (opts.body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) { setToken(""); }
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "خطأ " + res.status);
  return data;
}
function setToken(t) {
  token = t;
  if (t) sessionStorage.setItem("terbas_admin", t); else sessionStorage.removeItem("terbas_admin");
  $("login").hidden = !!t; $("app").hidden = !t; $("logout").hidden = !t;
}
function el(tag, text, attrs = {}) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = String(text);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "onclick") e.addEventListener("click", v); else e.setAttribute(k, v);
  }
  return e;
}
function table(rows, cols, onRow) {
  const t = el("table"), head = el("tr");
  cols.forEach(([, label]) => head.append(el("th", label)));
  t.append(head);
  rows.forEach((r) => {
    const tr = el("tr");
    cols.forEach(([key]) => tr.append(el("td", typeof key === "function" ? key(r) : r[key] ?? "")));
    if (onRow) { tr.style.cursor = "pointer"; tr.addEventListener("click", () => onRow(r)); }
    t.append(tr);
  });
  return t;
}
function form(fields, submitLabel, onSubmit) {
  const box = el("div", null, { class: "card" }), inputs = {};
  fields.forEach(([name, label, type]) => {
    let i;
    if (Array.isArray(type)) { i = el("select"); type.forEach(([v, l]) => i.append(el("option", l, { value: v }))); }
    else i = el("input", null, { placeholder: label, type: type || "text" });
    inputs[name] = i; box.append(i);
  });
  const err = el("p", null, { class: "err" });
  // off while it's being sent: a second press would record the same payment twice
  const btn = el("button", submitLabel, { onclick: async () => {
    err.textContent = "";
    const vals = {};
    for (const [k, i] of Object.entries(inputs)) vals[k] = i.value.trim();
    btn.disabled = true;
    try { await onSubmit(vals); } catch (e) { err.textContent = e.message; } finally { btn.disabled = false; }
  } });
  box.append(btn, err);
  return box;
}
const view = () => { const v = $("view"); v.replaceChildren(); return v; };
const view_append = (n) => $("view").append(n);
const num = (v) => (v === "" ? null : Number(v));

const tabs = {
  async stats() {
    const s = await api("/admin/stats");
    view().append(table([s], [["customers", "عملاء"], ["partners", "شركاء"], ["orders", "طلبات"],
      ["delivered_paid", "مكتملة ومدفوعة"], ["sales", "مبيعات"], ["commission", "عمولة"], ["points_payouts", "مدفوع عن النقاط"],
      ["cancel_requests_waiting", "طلبات إلغاء تنتظر"], ["objections_waiting", "اعتراضات تنتظر"]]));
    if (s.cash_not_recorded.count) view_append(el("p", `${s.cash_not_recorded.count} طلب كاش تسلّم بمجموع ${s.cash_not_recorded.total} ريال وما سجلت الورشة أو المحل إنها استلمت المبلغ. لين يتسجل ما تنحسب عمولتك. افتح الطلب من تبويب الطلبات وسجله بعد ما تتأكد من العميل.`, { class: "err" }));
    view_append(el("h3", "السطحات"));
    view_append(table([{ ...s.tows, terbas: Math.round((s.tows.collected - s.tows.to_drivers) * 100) / 100 }],
      [["count", "عددها"], ["collected", "انحصل من العملاء"], ["to_drivers", "للسواقين"], ["terbas", "لترباس"]]));
    const f = s.loyalty_fund;
    view_append(el("h3", "صندوق نقاط الولاء (5% من الورش)"));
    view_append(table([f], [["from_partners", "من الورش والمحلات"], ["from_terbas_bonus", "من ترباس (مكافآت الفئات)"],
      ["payouts", "دُفع للورش عن النقاط"], ["balance", "الرصيد"]]));
    view_append(el("p", "كل نقطة يقابلها 0.05 ريال بالصندوق، والنقاط تنتهي بعد سنتين وتبقى قيمتها بالصندوق."));
    view_append(el("h3", "المحافظ"));
    view_append(table([s.wallets], [["bonus_paid_by_terbas", "هدايا الشحن (من عمولة ترباس)"], ["topups_waiting", "شحن ينتظر"], ["refunds_waiting", "استرجاع كاش ينتظر"]]));
    view_append(el("p", s.wallets.topups_on ? "شحن المحفظة: شغال" : "شحن المحفظة: موقف. لا تشغله قبل تسجيل المحفظة عند ساما (شوف ملاحظات الإطلاق)."));
    view_append(form([], s.wallets.topups_on ? "أوقف الشحن" : "شغّل الشحن", async () => {
      if (!s.wallets.topups_on && !confirm("تأكدت إن المحفظة مسجلة عند ساما؟")) return;
      await api("/admin/topups", { method: "PUT", body: { on: !s.wallets.topups_on } }); tabs.stats();
    }));
  },
  async companies() {
    const rows = await api("/admin/companies");
    const v = view();
    v.append(el("p", "ترباس للشركات: المسؤول يدخل برقمه ويضيف موظفينه. الدفع مقدم (محفظة) أو آخر الشهر بحد ائتماني."));
    v.append(form([["name", "اسم الشركة"], ["manager_phone", "جوال مسؤول الأسطول"], ["manager_name", "اسم المسؤول"],
      ["billing", "الدفع", [["prepaid", "مقدم (شحن رصيد)"], ["monthly", "آخر الشهر"]]], ["credit_limit", "الحد الائتماني (للدفع آخر الشهر)", "number"],
      ["approval_limit", "الطلبات فوق هالمبلغ تحتاج موافقة المسؤول", "number"], ["cr_number", "السجل التجاري (اختياري)"],
      ["vat_number", "الرقم الضريبي (اختياري)"]], "أضف شركة", async (f) => {
      await api("/admin/companies", { body: { ...f, credit_limit: num(f.credit_limit) ?? 0, approval_limit: num(f.approval_limit) ?? 500 } });
      tabs.companies();
    }));
    v.append(table(rows, [["name", "الشركة"], [(r) => (r.billing === "monthly" ? "آخر الشهر" : "مقدم"), "الدفع"],
      ["balance", "الرصيد"], ["month_spend", "صرف الشهر"], ["members", "الموظفين"]], async (r) => {
      view_append(el("h3", "سجّل سداد من " + r.name));
      view_append(form([["amount", "المبلغ", "number"], ["note", "ملاحظة"]], "سجّل السداد", async (d) => {
        await api(`/admin/companies/${r.id}/payment`, { body: { amount: Number(d.amount), note: d.note } }); tabs.companies();
      }));
    }));
  },
  async topups() {
    const rows = await api("/admin/topups");
    view().append(el("p", "أكد الشحن بس بعد ما تشوف المبلغ بكشف حسابك البنكي واكتب رقم العملية، لا تأكد من صورة إيصال. كل عملية بنكية تأكد شحن واحد بس. الزيادة تنضاف تلقائياً من عمولة ترباس، مو من صندوق الولاء. قبل الإطلاق: الأرصدة المدفوعة مقدماً قد تحتاج مراجعة من البنك المركزي (ساما)."));
    view_append(table(rows, [["who", "من"], ["amount", "المبلغ"], [(r) => ({ transfer: "تحويل", sadad: "سداد", card: "بطاقة" }[r.method] || r.method), "الطريقة"],
      [(r) => ({ pending: "ينتظر", confirmed: "مؤكد", rejected: "مرفوض" }[r.status]), "الحالة"], [(r) => r.at.slice(0, 16), "الوقت"]], (r) => {
      if (r.status !== "pending") return;
      view_append(form([["bank_ref", "رقم العملية من كشف الحساب البنكي"], ["amount", `المبلغ اللي وصل فعلاً (${r.amount})`, "number"]], "أكد الشحن", async (d) => {
        if (!confirm(`تضيف ${d.amount || r.amount} ريال لـ ${r.who}؟ ما ينلغي بعد التأكيد.`)) return;
        await api(`/admin/topups/${r.id}`, { body: { confirm: true, amount: num(d.amount), bank_ref: d.bank_ref } }); tabs.topups();
      }));
      view_append(form([], "ارفض", async () => { await api(`/admin/topups/${r.id}`, { body: { confirm: false } }); tabs.topups(); }));
    }));
  },
  async refunds() {
    const rows = await api("/admin/refunds");
    view().append(el("p", "طلبات دفعها العميل كاش للورشة أو المحل، وبعدها انلغت أو انقبل اعتراضه. رجّع له المبلغ كاش أو بتحويل (ما يرجع للمحفظة)، وبعدها سجّل. الشريك عليه المبلغ بكشف حسابه."));
    view_append(table(rows, [["order_id", "الطلب"], ["title", "الخدمة"], ["amount", "المبلغ"], ["customer", "العميل"], ["phone", "جواله"],
      [(r) => (r.paid ? "تم · " + r.note : "ينتظر"), "الحالة"]], (r) => {
      if (r.paid) return;
      view_append(form([["how", "كيف رجعته؟", [["cash", "كاش"], ["transfer", "تحويل بنكي"]]], ["ref", "رقم الحوالة (اختياري)"]], "سجّل إنه رجع", async (d) => {
        await api(`/admin/refunds/${r.order_id}`, { body: { how: d.how, ref: d.ref || "" } });
        tabs.refunds();
      }));
    }));
  },
  async objections() {
    const rows = await api("/admin/objections");
    view().append(el("p", "العميل يعترض خلال 3 أيام من تسليم الشغل، أو 7 أيام للقطعة اللي ما استخدمها. فلوس الورشة أو المحل محجوزة لين تقرر. الضمان يبقى بعدها مثل ما هو."));
    view_append(table(rows, [["order_id", "الطلب"], ["title", "الخدمة"], ["total", "المبلغ"], ["partner", "الورشة/المحل"],
      ["customer", "العميل"], ["reason", "سبب الاعتراض"], [(r) => ({ open: "ينتظر", refunded: "استرجع للعميل", released: "انصرف للورشة" }[r.status]), "الحالة"]], (r) => {
      if (r.status !== "open") return;
      view_append(el("h3", `اعتراض على طلب #${r.order_id}`));
      view_append(form([["note", "ملاحظة القرار"]], "رجّع الفلوس للعميل", async (d) => {
        await api(`/admin/objections/${r.id}`, { body: { decision: "refund", note: d.note } }); tabs.objections(); }));
      view_append(form([["note", "ملاحظة القرار"]], "اصرفها للورشة/المحل", async (d) => {
        await api(`/admin/objections/${r.id}`, { body: { decision: "release", note: d.note } }); tabs.objections(); }));
    }));
  },
  async payouts() {
    const rows = await api("/admin/payouts");
    view().append(el("p", "الرصيد بالموجب: ترباس عليها للشريك. بالسالب: الشريك عليه لترباس. المحجوز ينتظر انتهاء مدة الاعتراض. اضغط على شريك تشوف كشفه."));
    view_append(table(rows, [["partner", "الشريك"], ["due_to_partner", "له"], ["due_from_partner", "عليه"], ["held", "محجوز"],
      ["paid_to_partner", "دفعنا له"], ["received_from_partner", "استلمنا منه"], ["balance", "الرصيد"]], async (r) => {
      const st = await api(`/admin/partners/${r.partner_id}/statement`);
      view_append(el("h3", `كشف ${r.partner}`));
      if (st.penalties) view_append(el("p", `غرامات غش: ${st.penalties} ريال`, { class: "err" }));
      view_append(table(st.lines, [["order_id", "الطلب"], ["title", "الخدمة"], ["total", "المبلغ"], ["tow_fee", "سطحة"],
        [(x) => (x.paid_to === "partner" ? "الشريك (كاش)" : "ترباس"), "استلم الفلوس"], ["commission", "عمولة"], ["loyalty", "ولاء"],
        ["points_payout", "عن النقاط"], ["net", "الصافي"], [(x) => (x.held ? (x.objection_open ? "اعتراض مفتوح" : "محجوز") : x.status === "refunded" ? "مسترجع" : x.status === "cancelled" ? "ملغي بعد ما دفع" : "مستحق"), "الحالة"]]));
      view_append(form([["direction", "الاتجاه", [["to_partner", "دفعنا للشريك"], ["from_partner", "استلمنا من الشريك"]]],
        ["amount", "المبلغ", "number"], ["note", "ملاحظة (رقم التحويل)"]], "سجّل الدفعة", async (d) => {
        await api(`/admin/partners/${r.partner_id}/settlement`, { body: { direction: d.direction, amount: Number(d.amount), note: d.note } }); tabs.payouts();
      }));
      view_append(el("h3", "تسجيل غش قطع أصلية (يدوي، بدليل)"));
      view_append(el("p", "يرجع للعميل فلوسه كاملة، ويوقف حساب المحل، وتنضاف الغرامة على المحل وتنخصم من فلوسه المحجوزة والباقي دين عليه. لا تسجلها إلا بدليل مثل تقرير الوكيل."));
      view_append(form([["order_id", "رقم الطلب", "number"], ["reason", "وش اللي صار"], ["evidence", "الدليل (مثلاً تقرير الوكيل)"]], "سجّل حالة الغش", async (d) => {
        if (!confirm("متأكد؟ بيتوقف المحل وتنضاف الغرامة")) return;
        await api(`/admin/partners/${r.partner_id}/fraud`, { body: { order_id: num(d.order_id), reason: d.reason, evidence: d.evidence } }); tabs.payouts();
      }));
    }));
  },
  async genuine() {
    const rows = await api("/admin/genuine-invoices");
    view().append(el("p", "وافق بس إذا QR الفاتورة يطلع اسم الوكيل أو الموزع المعتمد ورقمه الضريبي، والقطعة والكمية مطابقة. المحل يقدر يبيع أصلي بقد الكمية بس، والزايد يطلع تجاري."));
    view_append(table(rows, [["partner", "المحل"], ["product", "القطعة"], ["part_number", "رقم القطعة"], ["supplier_name", "المورد"],
      ["supplier_vat", "رقمه الضريبي"], ["quantity", "الكمية"], [(r) => ({ pending: "ينتظر", approved: "معتمدة", rejected: "مرفوضة" }[r.status]), "الحالة"]], (r) => {
      const f = el("figure"); const img = el("img"); img.src = r.image_url; img.alt = "فاتورة الوكيل"; f.append(img); view_append(f);
      if (r.status !== "pending") return;
      view_append(form([["note", "ملاحظة"]], "اعتمد الفاتورة", async (d) => {
        await api(`/admin/genuine-invoices/${r.id}`, { body: { approve: true, note: d.note } }); tabs.genuine(); }));
      view_append(form([["note", "سبب الرفض"]], "ارفض", async (d) => {
        await api(`/admin/genuine-invoices/${r.id}`, { body: { approve: false, note: d.note } }); tabs.genuine(); }));
    }));
  },
  async cars() {
    const rows = await api("/admin/unlisted-cars");
    view().append(el("p", "سيارات كتبها العملاء لأنها مو بالقائمة. لين تضيفها، التطبيق يقول للعميل إنه ما يقدر يأكد المناسب لسيارته."));
    if (!rows.length) view_append(el("p", "ما فيه سيارات تنتظر."));
    rows.forEach((r) => {
      const box = el("div", null, { class: "card" });
      box.append(el("h4", `${r.make} ${r.model} · ${r.years.join("، ")} · ${r.cars} سيارة`));
      const fields = [["model_ar", "اسم الموديل بالعربي"], ["model_en", "اسمه بالإنجليزي"], ["year_from", "من سنة"], ["year_to", "لين سنة"]];
      if (!r.brand_id) fields.unshift(["brand_ar", "الماركة بالعربي"], ["brand_en", "الماركة بالإنجليزي"]);
      box.append(form(fields, "أضفها للقائمة", async (d) => {
        await api("/admin/vehicles", { body: { ...d, brand_id: r.brand_id, car_ids: r.car_ids,
          year_from: Number(d.year_from), year_to: Number(d.year_to) } });
        tabs.cars();
      }));
      view_append(box);
    });
  },
  async tow() {
    const rows = await api("/admin/tow-drivers");
    view().append(el("p", "سواق السطحة اللي تتفق معه. من صفحة أي طلب فيه سطحة، تطلع لك رسالة جاهزة ترسلها له بالواتساب. أسعار السطحة ونصيب السواق تتعدل من تبويب النسب."));
    view_append(table(rows.filter((d) => d.active), [["name", "الاسم"], ["phone", "الجوال"]], async (d) => {
      if (!confirm(`تشيل ${d.name}؟`)) return;
      await api(`/admin/tow-drivers/${d.id}`, { method: "DELETE" }); tabs.tow();
    }));
    view_append(form([["name", "اسم السواق"], ["phone", "جواله"]], "أضف السواق", async (d) => {
      await api("/admin/tow-drivers", { body: d }); tabs.tow();
    }));
  },
  async rates() {
    const rows = await api("/admin/rates");
    const v = view();
    v.append(el("p", "النسب تنطبق على الطلبات الجديدة بس، وكل طلب قديم يبقى على نسبته."));
    rows.forEach((r) => v.append(form([["percent", `${r.label} (الحين ${r.percent}${r.unit === "SAR" ? " ريال" : r.unit === "km" ? " كم" : "%"})`, "number"]], "حفظ", async (d) => {
      // an empty box would save 0%, and Terbas would earn nothing from every new order
      if (d.percent === "") throw new Error("اكتب النسبة أول");
      if (!confirm(`${r.label}: من ${r.percent} إلى ${d.percent}؟`)) return;
      await api(`/admin/rates/${r.key}`, { method: "PUT", body: { percent: Number(d.percent) } }); tabs.rates();
    })));
  },
  async cancels() {
    const rows = await api("/admin/cancel-requests");
    view().append(el("p", "الورشة ما تقدر تلغي بعد ما تقبل. اضغط على الطلب عشان توافق أو ترفض. الموافقة تنزل التزام الورشة."));
    view_append(table(rows, [["order_id", "الطلب"], ["title", "الخدمة"], ["partner", "الورشة"], ["reason", "السبب"],
      [(r) => ({ pending: "ينتظر", approved: "موافق", rejected: "مرفوض" }[r.status]), "الحالة"]], async (r) => {
      await openChat(r.order_id);
      if (r.status !== "pending") return;
      view_append(form([["note", "ملاحظة (اختياري)"]], "وافق على الإلغاء", async (d) => {
        await api(`/admin/cancel-requests/${r.id}`, { body: { approve: true, note: d.note } }); tabs.cancels();
      }));
      view_append(form([["note", "سبب الرفض (اختياري)"]], "ارفض، يكمل الشغل", async (d) => {
        await api(`/admin/cancel-requests/${r.id}`, { body: { approve: false, note: d.note } }); tabs.cancels();
      }));
    }));
  },
  async noshows() {
    const rows = await api("/admin/no-shows");
    view().append(el("p", "3 مرات عدم حضور خلال 90 يوم توقف العميل عن الطلب 14 يوم. اضغط على السطر لو تبي تشيل الاحتساب."));
    view_append(table(rows, [["order_id", "الطلب"], ["title", "الخدمة"], ["customer", "العميل"], ["partner", "الورشة"],
      [(r) => (r.suspended_until ? "موقوف لين " + r.suspended_until.slice(0, 10) : "—"), "الإيقاف"]], async (r) => {
      if (confirm("تشيل عدم الحضور عن هالطلب؟")) { await api(`/admin/no-shows/${r.order_id}/undo`, { method: "POST" }); tabs.noshows(); }
    }));
  },
  async orders() {
    const rows = await api("/orders");
    view().append(table(rows, [["id", "#"], ["title", "الطلب"], ["partner_name", "الشريك"], ["status", "الحالة"],
      ["payment_status", "الدفع"], ["total", "المبلغ"], [(r) => r.created_at.slice(0, 16), "التاريخ"]], (r) => openChat(r.id)));
  },
  async chats() {
    const rows = await api("/admin/conversations");
    view().append(table(rows, [["order_id", "الطلب"], ["messages", "رسائل"], [(r) => r.last_at.slice(0, 16), "آخر رسالة"]],
      (r) => openChat(r.order_id)));
  },
  async partners() {
    const [rows, areas] = await Promise.all([api("/admin/partners"), api("/areas")]);
    const v = view();
    v.append(form([["kind", "النوع", [["workshop", "ورشة"], ["parts", "قطع غيار"], ["tires", "كفرات"], ["batteries", "بطاريات"], ["oils", "زيوت"]]],
      ["legal_name", "الاسم (ما يظهر للعميل)"], ["phone", "جوال الشريك"], ["area_id", "المنطقة", areas.map((a) => [a.id, a.name])],
      ["map_url", "رابط الموقع (https)"], ["google_rating", "تقييم قوقل", "number"],
      ["vat_number", "الرقم الضريبي (15 رقم، اختياري)"], ["cr_number", "السجل التجاري (اختياري)"]], "أضف شريك", async (f) => {
      await api("/admin/partners", { body: { ...f, area_id: Number(f.area_id), google_rating: num(f.google_rating) } });
      tabs.partners();
    }));
    v.append(table(rows, [["code", "الكود"], ["legal_name", "الاسم"], ["kind", "النوع"], ["phone", "الجوال"],
      ["google_rating", "قوقل"], [(r) => r.vat_number || "—", "الرقم الضريبي"], [(r) => (r.active ? "فعال" : "موقوف"), "الحالة"]], async (r) => {
      if (confirm((r.active ? "إيقاف " : "تفعيل ") + r.legal_name + "؟")) {
        await api(`/admin/partners/${r.id}/active?active=${!r.active}`, { method: "POST" }); tabs.partners();
      }
    }));
  },
  async rewards() {
    const [rows, brands] = await Promise.all([api("/admin/rewards"), api("/vehicles/brands")]);
    const v = view();
    v.append(form([["q", "ابحث عن الخدمة"], ["brand_id", "الماركة", [["", "كل الماركات"], ...brands.map((b) => [b.id, b.name_ar])]],
      ["points_cost", "النقاط المطلوبة", "number"]], "أضف سعر مكافأة", async (f) => {
      const svc = (await api("/services?q=" + encodeURIComponent(f.q)))[0];
      if (!svc) throw new Error("ما لقيت الخدمة");
      await api("/admin/rewards", { body: { service_def_id: svc.id, brand_id: num(f.brand_id), points_cost: Number(f.points_cost) } });
      tabs.rewards();
    }));
    const bname = Object.fromEntries(brands.map((b) => [b.id, b.name_ar]));
    v.append(table(rows, [["service_name", "الخدمة"], [(r) => bname[r.brand_id] || "كل الماركات", "الماركة"], [(r) => (r.points_cost > 1 ? r.points_cost : "حسب سعر الورشة"), "النقاط"]]));
  },
  async promos() {
    view().append(form([["title", "العنوان"], ["body", "النص"]], "أضف عرض للصفحة الرئيسية", async (f) => {
      await api("/admin/promotions", { body: f }); alert("انضاف");
    }));
  },
  async reports() {
    const rows = await api("/admin/reports");
    view().append(table(rows, [["order_id", "الطلب"], ["from", "من"], ["reason", "السبب"], ["status", "الحالة"]],
      async (r) => { await openChat(r.order_id); if (r.status === "open" && confirm("أقفل البلاغ؟")) {
        await api(`/admin/reports/${r.id}/close`, { method: "POST" }); } }));
  },
  async support() {
    const rows = await api("/admin/support");
    view().append(table(rows, [["who", "من"], ["last", "آخر رسالة"], [(r) => (r.waiting ? "ينتظر رد" : "تم الرد"), "الحالة"],
      [(r) => r.at.slice(0, 16), "الوقت"]], (r) => openSupport(r.role, r.subject_id, r.who)));
  },
  async warranty() {
    const rows = await api("/admin/warranty-reviews");
    view().append(table(rows, [["order_id", "الطلب"], ["partner_id", "الشريك"],
      [(r) => (!r.needed_warranty ? "ما احتاج" : r.honored ? "التزموا" : "ماطلوا"), "النتيجة"], ["comment", "تعليق"]]));
  },
};

const PHOTO_NAMES = { old_before: "القديمة قبل الفك", old_after: "القديمة بعد الفك", new_before: "الجديدة قبل التركيب", new_after: "الجديدة بعد التركيب" };

async function openChat(orderId) {
  const [msgs, order] = await Promise.all([api(`/orders/${orderId}/messages`), api(`/orders/${orderId}`)]);
  const v = view();
  v.append(el("h3", "محادثة الطلب #" + orderId));
  const photos = Object.entries(order.photos || {});
  if (photos.length) {
    const box = el("div", null, { class: "photos" });
    photos.forEach(([k, url]) => { const f = el("figure"); const img = el("img"); img.src = url; img.alt = PHOTO_NAMES[k] || k;
      f.append(img, el("figcaption", PHOTO_NAMES[k] || k)); box.append(f); });
    v.append(el("h4", "صور القطع"), box);
  }
  if (order.tow) v.append(await towBox(order));
  if (order.payment_method === "cash" && order.payment_status === "unpaid" && order.status === "delivered") {
    v.append(el("p", `الطلب تسلّم وما سجّل الشريك إنه استلم ${order.total} ريال كاش.`));
    v.append(form([], "العميل دفع كاش، سجّله", async () => {
      if (!confirm("تأكدت من العميل إنه دفع؟ بتنحسب العمولة وتطلع الفاتورة.")) return;
      await api(`/orders/${orderId}/cash-received`, { method: "POST" }); await openChat(orderId);
    }));
  }
  if (["pending_confirm", "confirmed", "in_progress"].includes(order.status)) {
    v.append(form([["reason", "سبب الإلغاء"]], "ألغِ الطلب ورجّع للعميل فلوسه", async (d) => {
      if (!d.reason) throw new Error("اكتب السبب");
      if (!confirm(`تلغي الطلب #${orderId}؟ ما يرجع بعد الإلغاء.`)) return;
      await api(`/orders/${orderId}/cancel`, { body: d }); await openChat(orderId);
    }));
  }
  if (!msgs.length) v.append(el("p", "ما فيه رسائل"));
  msgs.forEach((m) => v.append(el("div", `${m.from === "customer" ? "العميل" : m.from === "partner" ? "الشريك" : "الإدارة"}: ${m.body}`,
    { class: "msg " + m.from })));
}

// The admin sends the tow driver the job by WhatsApp: the button only opens WhatsApp with the message ready.
async function towBox(o) {
  const box = el("div", null, { class: "card" });
  const truck = o.tow_truck === "hydraulic" ? "سطحة هيدروليك" : "سطحة عادية";
  box.append(el("h4", `${truck} ${o.tow_trip === "round" ? "روحة ورجعة" : "روحة"} · ${o.tow_fee} ريال`));
  const drivers = (await api("/admin/tow-drivers")).filter((d) => d.active);
  if (!drivers.length) { box.append(el("p", "أضف سواق السطحة من تبويب السطحة أول.")); return box; }
  // what customers type stays on its own line, so it can't pass for another line of the message
  const one = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const lines = [
    `السلام عليكم، طلب سطحة من ترباس #${o.id}`,
    `النوع: ${truck}، ${o.tow_trip === "round" ? "روحة ورجعة" : "روحة بس"}`,
    `مكان السيارة: ${one(o.tow_address) || "-"}`,
    `الورشة: ${o.provider_code || o.partner_name}${o.partner_area ? " · " + o.partner_area : ""}${o.partner_map_url ? "\n" + o.partner_map_url : ""}`,
    `السيارة: ${one(o.car)}${o.plate ? " · لوحة " + one(o.plate) : ""}`,
    `جوال العميل: ${(o.customer_phone || "").replace(/^\+966/, "0")}`,
  ];
  const text = lines.join("\n");
  box.append(el("pre", text));
  drivers.forEach((d) => {
    const url = `https://wa.me/${d.phone.replace(/\D/g, "")}?text=${encodeURIComponent(text)}`;
    box.append(el("a", `أرسلها بالواتساب لـ ${d.name}`, { href: url, target: "_blank", rel: "noopener", class: "button" }));
  });
  box.append(el("p", "الزر يفتح الواتساب والرسالة جاهزة، وأنت اللي ترسلها."));
  return box;
}

async function openSupport(role, id, who) {
  const msgs = await api(`/admin/support/${role}/${id}`);
  const v = view();
  v.append(el("h3", "الدعم الفني · " + who));
  msgs.forEach((m) => v.append(el("div", `${m.from === "support" ? "الدعم" : who}: ${m.body}`, { class: "msg " + m.from })));
  v.append(form([["body", "ردك"]], "أرسل الرد", async (d) => {
    await api(`/admin/support/${role}/${id}`, { body: d });
    await openSupport(role, id, who);
  }));
}

$("send").addEventListener("click", async () => {
  $("msg").textContent = "";
  try {
    await api("/auth/otp/request", { body: { phone: $("phone").value, role: "admin" } });
    $("code").hidden = false; $("verify").hidden = false;
  } catch (e) { $("msg").textContent = e.message; }
});
$("verify").addEventListener("click", async () => {
  $("msg").textContent = "";
  try {
    const r = await api("/auth/otp/verify", { body: { phone: $("phone").value, code: $("code").value, role: "admin" } });
    setToken(r.token); tabs.stats();
  } catch (e) { $("msg").textContent = e.message; }
});
$("logout").addEventListener("click", async () => { try { await api("/auth/logout", { method: "POST" }); } catch {} setToken(""); });
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () =>
  tabs[b.dataset.tab]().catch((e) => { view().append(el("p", e.message, { class: "err" })); })));
setToken(token);
if (token) tabs.stats().catch(() => {});
