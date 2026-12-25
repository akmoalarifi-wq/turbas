import { useEffect, useState } from "react";
import { FlatList, ScrollView, View } from "react-native";
import { api } from "../../../lib/api";
import { Button, Card, Chip, ErrorText, Input, T } from "../../../components/ui";

type Cat = { id: number; name: string; icon: string };
type Row = { service_def_id: number; name: string; price: number | null; general_price: number | null };
type Opt = { id: number; name_ar: string };
type Scope = { kind: "all" } | { kind: "group"; group: string } | { kind: "brand"; brand_id: number } | { kind: "model"; brand_id: number; model_id: number };

const GROUPS = [["asian", "ياباني وكوري"], ["american", "أمريكي"], ["european", "أوروبي"], ["chinese", "صيني"]];

/** Price board: pick a section and which cars the prices are for, type prices, save them all at once.
 *  The customer always sees the most specific price for their car: model, then make, then group, then all cars. */
export default function PriceBoard() {
  const [cats, setCats] = useState<Cat[]>([]);
  const [cat, setCat] = useState<number | null>(null);
  const [scope, setScope] = useState<Scope>({ kind: "all" });
  const [brands, setBrands] = useState<Opt[]>([]);
  const [models, setModels] = useState<Opt[]>([]);
  const [picking, setPicking] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [prices, setPrices] = useState<Record<number, string>>({});
  const [days, setDays] = useState("1");
  const [warranty, setWarranty] = useState("30");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api<Cat[]>("/categories").then((c) => { setCats(c); setCat(c[0]?.id ?? null); }); }, []);
  const scopeQuery = () => scope.kind === "group" ? { group: scope.group } : scope.kind === "brand" ? { brand_id: scope.brand_id }
    : scope.kind === "model" ? { model_id: scope.model_id } : {};
  useEffect(() => {
    if (!cat || picking) return;
    setMsg(null); setErr(null);
    api<Row[]>("/partner/price-board", { query: { category_id: cat, ...scopeQuery() } }).then((r) => {
      setRows(r);
      setPrices(Object.fromEntries(r.map((x) => [x.service_def_id, x.price === null ? "" : String(x.price)])));
    }).catch((e) => setErr(e.message));
  }, [cat, scope, picking]);

  const pickSpecific = async () => {
    setPicking(true);
    if (!brands.length) setBrands(await api<Opt[]>("/vehicles/brands"));
  };
  const pickBrand = async (b: Opt) => { setScope({ kind: "brand", brand_id: b.id }); setModels(await api<Opt[]>("/vehicles/models", { query: { brand_id: b.id } })); };

  const save = async () => {
    setBusy(true); setErr(null); setMsg(null);
    try {
      const body = { ...scopeQuery(), duration_days: Number(days) || 1, warranty_days: Number(warranty) || 0,
        rows: rows.map((r) => ({ service_def_id: r.service_def_id, price: prices[r.service_def_id] ? Number(prices[r.service_def_id]) : null })) };
      const res = await api<{ saved: number }>("/partner/offers/bulk", { body });
      setMsg(`انحفظ ${res.saved} سعر`);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const brandName = (id: number) => brands.find((b) => b.id === id)?.name_ar ?? "";
  const scopeLabel = scope.kind === "all" ? "كل السيارات" : scope.kind === "group" ? GROUPS.find((g) => g[0] === scope.group)![1]
    : scope.kind === "brand" ? `كل موديلات ${brandName(scope.brand_id)}` : `${brandName(scope.brand_id)} ${models.find((m) => m.id === scope.model_id)?.name_ar ?? ""}`;

  if (picking) {
    return (
      <ScrollView contentContainerStyle={{ padding: 16 }}>
        <T bold>اختر الماركة</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {brands.map((b) => <Chip key={b.id} label={b.name_ar} on={scope.kind !== "all" && "brand_id" in scope && scope.brand_id === b.id} onPress={() => pickBrand(b)} />)}
        </View>
        {(scope.kind === "brand" || scope.kind === "model") && (
          <>
            <T bold>كل الموديلات أو موديل واحد</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              <Chip label={`كل موديلات ${brandName(scope.brand_id)}`} on={scope.kind === "brand"} onPress={() => setScope({ kind: "brand", brand_id: scope.brand_id })} />
              {models.map((m) => <Chip key={m.id} label={m.name_ar} on={scope.kind === "model" && scope.model_id === m.id}
                onPress={() => setScope({ kind: "model", brand_id: scope.brand_id, model_id: m.id })} />)}
            </View>
          </>
        )}
        <Button title="تم" disabled={scope.kind !== "brand" && scope.kind !== "model"} onPress={() => setPicking(false)} />
        <Button kind="ghost" title="رجوع" onPress={() => { setScope({ kind: "all" }); setPicking(false); }} />
      </ScrollView>
    );
  }

  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows} keyExtractor={(r) => String(r.service_def_id)}
      ListHeaderComponent={
        <>
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            {cats.map((c) => <Chip key={c.id} label={`${c.icon} ${c.name}`} on={cat === c.id} onPress={() => setCat(c.id)} />)}
          </View>
          <T bold>الأسعار لـ: {scopeLabel}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            <Chip label="كل السيارات" on={scope.kind === "all"} onPress={() => setScope({ kind: "all" })} />
            {GROUPS.map(([g, n]) => <Chip key={g} label={n} on={scope.kind === "group" && scope.group === g} onPress={() => setScope({ kind: "group", group: g })} />)}
            <Chip label="ماركة أو موديل محدد" on={scope.kind === "brand" || scope.kind === "model"} onPress={pickSpecific} />
          </View>
          <Card>
            <T muted>{scope.kind === "all"
              ? "سعر أجرة اليد لكل السيارات. اترك الخانة فاضية للخدمة اللي ما تسويها."
              : "حط سعر خاص لهالسيارات بس للخدمات اللي سعرها يختلف. الخانة الفاضية يعني ينطبق سعر كل السيارات. والعميل يشوف دايم السعر الأدق لسيارته."}</T>
            <T muted>لو سيارة احتاجت شي زيادة وقت الشغل (مثل برمجة)، أرسل للعميل إضافة من صفحة الطلب.</T>
          </Card>
          <View style={{ flexDirection: "row-reverse", gap: 8 }}>
            <View style={{ flex: 1 }}><T muted>المدة بالأيام</T><Input keyboardType="decimal-pad" value={days} onChangeText={setDays} /></View>
            <View style={{ flex: 1 }}><T muted>الضمان بالأيام</T><Input keyboardType="number-pad" value={warranty} onChangeText={setWarranty} /></View>
          </View>
        </>
      }
      renderItem={({ item }) => (
        <Card>
          <View style={{ flexDirection: "row-reverse", alignItems: "center", justifyContent: "space-between" }}>
            <View style={{ flex: 1 }}>
              <T>{item.name}</T>
              {scope.kind !== "all" && <T muted>{item.general_price !== null ? `لكل السيارات: ${item.general_price}` : "ما لها سعر عام"}</T>}
            </View>
            <Input style={{ width: 110 }} placeholder={scope.kind === "all" ? "السعر" : "سعر خاص"} keyboardType="decimal-pad"
              value={prices[item.service_def_id] ?? ""} onChangeText={(v) => setPrices({ ...prices, [item.service_def_id]: v.replace(/[^0-9.]/g, "") })} />
          </View>
        </Card>
      )}
      ListFooterComponent={
        <>
          <ErrorText msg={err} />
          {!!msg && <T bold>{msg}</T>}
          <Button title="احفظ الكل" onPress={save} busy={busy} disabled={!rows.length} />
        </>
      } />
  );
}
