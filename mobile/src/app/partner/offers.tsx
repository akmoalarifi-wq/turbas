import { useEffect, useState } from "react";
import { FlatList, View } from "react-native";
import { api, sar } from "../../lib/api";
import { Button, Card, Chip, ErrorText, Input, T } from "../../components/ui";

type Offer = { id: number; service_def_id: number; service_name: string; price: number; duration_days: number;
  warranty_days: number; includes: string; excludes: string; active: boolean };
type Svc = { id: number; name: string };

export default function PartnerOffers() {
  const [rows, setRows] = useState<Offer[]>([]);
  const [editing, setEditing] = useState<Partial<Offer> | null>(null);
  const [q, setQ] = useState("");
  const [svcs, setSvcs] = useState<Svc[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = () => api<Offer[]>("/partner/offers").then(setRows);
  useEffect(() => { load(); }, []);
  useEffect(() => { if (q.length >= 2) api<Svc[]>("/services", { query: { q } }).then(setSvcs); else setSvcs([]); }, [q]);

  const save = async () => {
    if (!editing) return;
    setErr(null);
    const body = { service_def_id: editing.service_def_id, price: Number(editing.price), duration_days: Number(editing.duration_days || 1),
      warranty_days: Number(editing.warranty_days || 0), includes: editing.includes ?? "", excludes: editing.excludes ?? "", active: true };
    try {
      if (editing.id) await api(`/partner/offers/${editing.id}`, { method: "PUT", body });
      else await api("/partner/offers", { body });
      setEditing(null); setQ(""); await load();
    } catch (e: any) { setErr(e.message); }
  };

  if (editing) {
    return (
      <View style={{ padding: 16 }}>
        <T bold>{editing.service_name ?? "اختر الخدمة"}</T>
        {!editing.id && (
          <>
            <Input placeholder="ابحث عن الخدمة" value={q} onChangeText={setQ} />
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {svcs.map((s) => <Chip key={s.id} label={s.name} on={editing.service_def_id === s.id}
                onPress={() => setEditing({ ...editing, service_def_id: s.id, service_name: s.name })} />)}
            </View>
          </>
        )}
        <Input placeholder="سعر أجرة اليد (ريال)" keyboardType="decimal-pad" value={editing.price?.toString() ?? ""}
          onChangeText={(v) => setEditing({ ...editing, price: v as any })} />
        <Input placeholder="المدة بالأيام" keyboardType="decimal-pad" value={editing.duration_days?.toString() ?? ""}
          onChangeText={(v) => setEditing({ ...editing, duration_days: v as any })} />
        <Input placeholder="الضمان بالأيام" keyboardType="number-pad" value={editing.warranty_days?.toString() ?? ""}
          onChangeText={(v) => setEditing({ ...editing, warranty_days: v as any })} />
        <Input placeholder="يشمل" value={editing.includes ?? ""} onChangeText={(v) => setEditing({ ...editing, includes: v })} />
        <Input placeholder="لا يشمل" value={editing.excludes ?? ""} onChangeText={(v) => setEditing({ ...editing, excludes: v })} />
        <ErrorText msg={err} />
        <Button title="حفظ" onPress={save} disabled={!editing.service_def_id || !editing.price} />
        <Button kind="ghost" title="رجوع" onPress={() => setEditing(null)} />
      </View>
    );
  }
  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows.filter((r) => r.active)} keyExtractor={(r) => String(r.id)}
      ListHeaderComponent={<Button title="أضف خدمة وسعرها" onPress={() => setEditing({})} />}
      ListEmptyComponent={<T muted>ما أضفت أسعار للحين</T>}
      renderItem={({ item }) => (
        <Card onPress={() => setEditing(item)}>
          <T bold>{item.service_name} · {sar(item.price)}</T>
          <T muted>{item.duration_days} يوم · ضمان {item.warranty_days} يوم</T>
          <Button kind="ghost" title="إيقاف" onPress={async () => { await api(`/partner/offers/${item.id}`, { method: "DELETE" }); load(); }} />
        </Card>
      )} />
  );
}
