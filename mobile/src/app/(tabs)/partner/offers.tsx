import { useEffect, useState } from "react";
import { FlatList, View } from "react-native";
import { api } from "../../../lib/api";
import { Button, Card, Chip, ErrorText, Input, T } from "../../../components/ui";

type Cat = { id: number; name: string; icon: string };
type Row = { service_def_id: number; name: string; price: number | null };

/** One screen per section: type a price next to each service and save them all at once. Empty = not offered. */
export default function PriceBoard() {
  const [cats, setCats] = useState<Cat[]>([]);
  const [cat, setCat] = useState<number | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [prices, setPrices] = useState<Record<number, string>>({});
  const [days, setDays] = useState("1");
  const [warranty, setWarranty] = useState("30");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api<Cat[]>("/categories").then((c) => { setCats(c); setCat(c[0]?.id ?? null); }); }, []);
  useEffect(() => {
    if (!cat) return;
    setMsg(null);
    api<Row[]>("/partner/price-board", { query: { category_id: cat } }).then((r) => {
      setRows(r);
      setPrices(Object.fromEntries(r.map((x) => [x.service_def_id, x.price === null ? "" : String(x.price)])));
    }).catch((e) => setErr(e.message));
  }, [cat]);

  const save = async () => {
    setBusy(true); setErr(null); setMsg(null);
    try {
      const body = { duration_days: Number(days) || 1, warranty_days: Number(warranty) || 0,
        rows: rows.map((r) => ({ service_def_id: r.service_def_id, price: prices[r.service_def_id] ? Number(prices[r.service_def_id]) : null })) };
      const res = await api<{ saved: number }>("/partner/offers/bulk", { body });
      setMsg(`انحفظ ${res.saved} سعر`);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows} keyExtractor={(r) => String(r.service_def_id)}
      ListHeaderComponent={
        <>
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            {cats.map((c) => <Chip key={c.id} label={`${c.icon} ${c.name}`} on={cat === c.id} onPress={() => setCat(c.id)} />)}
          </View>
          <T muted>اكتب سعر أجرة اليد جنب كل خدمة تقدمها، واترك الخانة فاضية للي ما تسويها.</T>
          <View style={{ flexDirection: "row-reverse", gap: 8 }}>
            <View style={{ flex: 1 }}><T muted>المدة بالأيام</T><Input keyboardType="decimal-pad" value={days} onChangeText={setDays} /></View>
            <View style={{ flex: 1 }}><T muted>الضمان بالأيام</T><Input keyboardType="number-pad" value={warranty} onChangeText={setWarranty} /></View>
          </View>
        </>
      }
      renderItem={({ item }) => (
        <Card>
          <View style={{ flexDirection: "row-reverse", alignItems: "center", justifyContent: "space-between" }}>
            <View style={{ flex: 1 }}><T>{item.name}</T></View>
            <Input style={{ width: 110 }} placeholder="السعر" keyboardType="decimal-pad"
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
