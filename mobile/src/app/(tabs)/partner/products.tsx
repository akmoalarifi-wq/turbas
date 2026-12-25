import * as ImagePicker from "expo-image-picker";
import { useEffect, useState } from "react";
import { FlatList, Image, ScrollView, View } from "react-native";
import { api, mediaUrl, sar, uploadImage } from "../../../lib/api";
import { useAuth } from "../../../lib/auth";
import { Button, Card, Chip, ErrorText, Input, T } from "../../../components/ui";

type Product = { id: number; kind: string; name: string; brand: string; price: number; stock: number; active: boolean; image_url?: string | null };
type Ref = { tire_brands: string[]; battery_brands: string[]; oil_brands: string[]; oil_viscosities: string[];
  tire_sizes: string[]; battery_ah: number[] };
type Form = { id?: number; name: string; brand: string; grade: string; part_number: string; price: string; stock: string;
  warranty_days: string; size: string; ah: string; viscosity: string; volume_l: string };

const EMPTY: Form = { name: "", brand: "", grade: "", part_number: "", price: "", stock: "", warranty_days: "", size: "", ah: "", viscosity: "", volume_l: "" };
const KIND_NAME: Record<string, string> = { tires: "كفر", batteries: "بطارية", oils: "زيت", parts: "قطعة" };

export default function PartnerProducts() {
  const { partner } = useAuth();
  const kind = partner?.kind ?? "parts";
  const [rows, setRows] = useState<Product[]>([]);
  const [edits, setEdits] = useState<Record<number, { price?: string; stock?: string }>>({});
  const [ref, setRef] = useState<Ref | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => api<Product[]>("/partner/products").then((r) => { setRows(r); setEdits({}); });
  useEffect(() => { load(); api<Ref>("/reference").then(setRef); }, []);

  // name filled automatically from brand + spec, so a tire or battery takes a few taps
  const autoName = (f: Form) => [KIND_NAME[kind], f.brand, f.size, f.ah && `${f.ah} أمبير`, f.viscosity].filter(Boolean).join(" ");

  const openEdit = async (id: number) => {
    const p = await api<any>(`/partner/products/${id}`);
    setForm({ id, name: p.name, brand: p.brand, grade: p.grade, part_number: p.part_number, price: String(p.price),
      stock: String(p.stock), warranty_days: String(p.warranty_days || ""),
      size: p.tire_width ? `${p.tire_width}/${p.tire_aspect}R${p.tire_rim}` : "", ah: p.battery_ah ? String(p.battery_ah) : "",
      viscosity: p.viscosity ?? "", volume_l: p.volume_l ? String(p.volume_l) : "" });
  };

  const save = async () => {
    if (!form) return;
    setErr(null);
    const [w, rest] = form.size ? form.size.split("/") : [];
    const [a, r] = rest ? rest.split("R") : [];
    const body = {
      kind, name: form.name || autoName(form), brand: form.brand, grade: form.grade, part_number: form.part_number,
      price: Number(form.price), stock: Number(form.stock || 0), warranty_days: Number(form.warranty_days || 0),
      tire_width: w ? Number(w) : null, tire_aspect: a ? Number(a) : null, tire_rim: r ? Number(r) : null,
      battery_ah: form.ah ? Number(form.ah) : null, viscosity: form.viscosity || null,
      volume_l: form.volume_l ? Number(form.volume_l) : null, active: true };
    try {
      if (form.id) await api(`/partner/products/${form.id}`, { method: "PUT", body });
      else await api("/partner/products", { body });
      setForm(null); await load();
    } catch (e: any) { setErr(e.message); }
  };

  const saveInline = async () => {
    setErr(null); setMsg(null);
    const changes = Object.entries(edits).map(([id, e]) => ({ id: Number(id),
      price: e.price !== undefined && e.price !== "" ? Number(e.price) : undefined,
      stock: e.stock !== undefined && e.stock !== "" ? Number(e.stock) : undefined }));
    if (!changes.length) return;
    try { await api("/partner/products/bulk", { method: "PATCH", body: { rows: changes } }); setMsg(`انحفظ ${changes.length} منتج`); await load(); }
    catch (e: any) { setErr(e.message); }
  };

  if (form) {
    const brands = !ref ? [] : kind === "tires" ? ref.tire_brands : kind === "batteries" ? ref.battery_brands : kind === "oils" ? ref.oil_brands : [];
    const set = (k: keyof Form) => (v: string) => setForm({ ...form, [k]: v });
    const chips = (items: string[], k: keyof Form) => (
      <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
        {items.map((x) => <Chip key={x} label={x} on={form[k] === x} onPress={() => set(k)(form[k] === x ? "" : x)} />)}
      </View>
    );
    return (
      <ScrollView contentContainerStyle={{ padding: 16 }}>
        {brands.length > 0 && <><T bold>الماركة</T>{chips(brands, "brand")}</>}
        {kind === "tires" && ref && <><T bold>المقاس</T>{chips(ref.tire_sizes, "size")}</>}
        {kind === "batteries" && ref && <><T bold>الأمبير</T>{chips(ref.battery_ah.map(String), "ah")}</>}
        {kind === "oils" && ref && <><T bold>اللزوجة</T>{chips(ref.oil_viscosities, "viscosity")}
          <Input placeholder="الحجم باللتر" keyboardType="decimal-pad" value={form.volume_l} onChangeText={set("volume_l")} /></>}
        {kind === "parts" && <><Input placeholder="الماركة" value={form.brand} onChangeText={set("brand")} />
          <Input placeholder="رقم القطعة" value={form.part_number} onChangeText={set("part_number")} /></>}
        <T bold>الدرجة</T>{chips(["أصلي", "درجة أولى", "تجاري"], "grade")}
        <Input placeholder={autoName(form) || "اسم المنتج"} value={form.name} onChangeText={set("name")} />
        <View style={{ flexDirection: "row-reverse", gap: 8 }}>
          <View style={{ flex: 1 }}><Input placeholder="السعر" keyboardType="decimal-pad" value={form.price} onChangeText={set("price")} /></View>
          <View style={{ flex: 1 }}><Input placeholder="الكمية" keyboardType="number-pad" value={form.stock} onChangeText={set("stock")} /></View>
          <View style={{ flex: 1 }}><Input placeholder="الضمان (يوم)" keyboardType="number-pad" value={form.warranty_days} onChangeText={set("warranty_days")} /></View>
        </View>
        <ErrorText msg={err} />
        <Button title="حفظ" onPress={save} disabled={!(form.name || autoName(form).split(" ").length > 1) || !form.price} />
        <Button kind="ghost" title="رجوع" onPress={() => setForm(null)} />
      </ScrollView>
    );
  }

  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows.filter((r) => r.active)} keyExtractor={(r) => String(r.id)}
      ListHeaderComponent={<>
        <Button title="أضف منتج" onPress={() => setForm({ ...EMPTY })} />
        <T muted>عدّل السعر والكمية من القائمة مباشرة، وبعدها اضغط "احفظ التغييرات".</T>
      </>}
      ListEmptyComponent={<T muted>ما أضفت منتجات للحين</T>}
      ListFooterComponent={<>
        <ErrorText msg={err} />
        {!!msg && <T bold>{msg}</T>}
        {Object.keys(edits).length > 0 && <Button title="احفظ التغييرات" onPress={saveInline} />}
      </>}
      renderItem={({ item }) => (
        <Card>
          <View style={{ flexDirection: "row-reverse", alignItems: "center" }}>
            {!!item.image_url && <Image source={{ uri: mediaUrl(item.image_url)! }} style={{ width: 56, height: 56, borderRadius: 8, marginLeft: 8 }} />}
            <View style={{ flex: 1 }}><T bold>{item.name}</T><T muted>{item.brand} · {sar(item.price)}</T></View>
          </View>
          <View style={{ flexDirection: "row-reverse", gap: 8 }}>
            <View style={{ flex: 1 }}><Input placeholder={`السعر ${item.price}`} keyboardType="decimal-pad" value={edits[item.id]?.price ?? ""}
              onChangeText={(v) => setEdits({ ...edits, [item.id]: { ...edits[item.id], price: v } })} /></View>
            <View style={{ flex: 1 }}><Input placeholder={`الكمية ${item.stock}`} keyboardType="number-pad" value={edits[item.id]?.stock ?? ""}
              onChangeText={(v) => setEdits({ ...edits, [item.id]: { ...edits[item.id], stock: v } })} /></View>
          </View>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            <Chip label="تعديل" onPress={() => openEdit(item.id)} />
            <Chip label="نسخ" onPress={async () => { const r = await api<{ id: number }>(`/partner/products/${item.id}/duplicate`, { method: "POST" }); await load(); openEdit(r.id); }} />
            <Chip label={item.image_url ? "غيّر الصورة" : "أضف صورة"} onPress={async () => {
              const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7, allowsEditing: true, aspect: [1, 1] });
              if (r.canceled) return;
              try { await uploadImage(`/partner/products/${item.id}/image`, r.assets[0].uri, r.assets[0].mimeType ?? "image/jpeg"); load(); }
              catch (e: any) { setErr(e.message); }
            }} />
            <Chip label="إيقاف" onPress={async () => { await api(`/partner/products/${item.id}`, { method: "DELETE" }); load(); }} />
          </View>
        </Card>
      )} />
  );
}
