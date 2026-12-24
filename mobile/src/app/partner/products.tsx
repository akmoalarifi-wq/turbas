import { useEffect, useState } from "react";
import { FlatList, ScrollView, View } from "react-native";
import * as ImagePicker from "expo-image-picker";
import { Image } from "react-native";
import { api, mediaUrl, sar, uploadImage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, Card, Chip, ErrorText, Input, T } from "../../components/ui";

type Product = { id: number; kind: string; name: string; brand: string; price: number; stock: number; active: boolean; image_url?: string | null };
type Ref = { tire_brands: string[]; battery_brands: string[]; oil_brands: string[]; oil_viscosities: string[];
  tire_sizes: string[]; battery_ah: number[] };

const EMPTY = { name: "", brand: "", grade: "", part_number: "", price: "", stock: "", warranty_days: "", size: "", ah: "", viscosity: "" };

export default function PartnerProducts() {
  const { partner } = useAuth();
  const kind = partner?.kind ?? "parts";
  const [rows, setRows] = useState<Product[]>([]);
  const [ref, setRef] = useState<Ref | null>(null);
  const [form, setForm] = useState<typeof EMPTY | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = () => api<Product[]>("/partner/products").then(setRows);
  useEffect(() => { load(); api<Ref>("/reference").then(setRef); }, []);

  const save = async () => {
    if (!form) return;
    setErr(null);
    const [w, rest] = form.size ? form.size.split("/") : [];
    const [a, r] = rest ? rest.split("R") : [];
    try {
      await api("/partner/products", { body: {
        kind, name: form.name, brand: form.brand, grade: form.grade, part_number: form.part_number,
        price: Number(form.price), stock: Number(form.stock || 0), warranty_days: Number(form.warranty_days || 0),
        tire_width: w ? Number(w) : null, tire_aspect: a ? Number(a) : null, tire_rim: r ? Number(r) : null,
        battery_ah: form.ah ? Number(form.ah) : null, viscosity: form.viscosity || null } });
      setForm(null); await load();
    } catch (e: any) { setErr(e.message); }
  };

  if (form) {
    const brands = !ref ? [] : kind === "tires" ? ref.tire_brands : kind === "batteries" ? ref.battery_brands : kind === "oils" ? ref.oil_brands : [];
    const set = (k: keyof typeof EMPTY) => (v: string) => setForm({ ...form, [k]: v });
    return (
      <ScrollView contentContainerStyle={{ padding: 16 }}>
        <Input placeholder="اسم المنتج" value={form.name} onChangeText={set("name")} />
        {brands.length > 0 && <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {brands.map((b) => <Chip key={b} label={b} on={form.brand === b} onPress={() => set("brand")(b)} />)}
        </View>}
        {kind === "parts" && <Input placeholder="الماركة" value={form.brand} onChangeText={set("brand")} />}
        {kind === "parts" && <Input placeholder="رقم القطعة" value={form.part_number} onChangeText={set("part_number")} />}
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {["أصلي", "درجة أولى", "تجاري"].map((g) => <Chip key={g} label={g} on={form.grade === g} onPress={() => set("grade")(g)} />)}
        </View>
        {kind === "tires" && ref && <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {ref.tire_sizes.map((s) => <Chip key={s} label={s} on={form.size === s} onPress={() => set("size")(s)} />)}
        </View>}
        {kind === "batteries" && ref && <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {ref.battery_ah.map((n) => <Chip key={n} label={`${n}A`} on={form.ah === String(n)} onPress={() => set("ah")(String(n))} />)}
        </View>}
        {kind === "oils" && ref && <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {ref.oil_viscosities.map((v) => <Chip key={v} label={v} on={form.viscosity === v} onPress={() => set("viscosity")(v)} />)}
        </View>}
        <Input placeholder="السعر (ريال)" keyboardType="decimal-pad" value={form.price} onChangeText={set("price")} />
        <Input placeholder="الكمية المتوفرة" keyboardType="number-pad" value={form.stock} onChangeText={set("stock")} />
        <Input placeholder="الضمان بالأيام" keyboardType="number-pad" value={form.warranty_days} onChangeText={set("warranty_days")} />
        <ErrorText msg={err} />
        <Button title="حفظ" onPress={save} disabled={!form.name || !form.price} />
        <Button kind="ghost" title="رجوع" onPress={() => setForm(null)} />
      </ScrollView>
    );
  }
  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows.filter((r) => r.active)} keyExtractor={(r) => String(r.id)}
      ListHeaderComponent={<Button title="أضف منتج" onPress={() => setForm({ ...EMPTY })} />}
      ListEmptyComponent={<T muted>ما أضفت منتجات للحين</T>}
      ListFooterComponent={<ErrorText msg={err} />}
      renderItem={({ item }) => (
        <Card>
          <T bold>{item.name} · {sar(item.price)}</T>
          {!!item.image_url && <Image source={{ uri: mediaUrl(item.image_url)! }} style={{ width: 90, height: 90, borderRadius: 8, alignSelf: "flex-end" }} />}
          <T muted>{item.brand} · المتوفر {item.stock}</T>
          <Button kind="ghost" title={item.image_url ? "غيّر الصورة" : "أضف صورة"} onPress={async () => {
            const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7, allowsEditing: true, aspect: [1, 1] });
            if (r.canceled) return;
            try { await uploadImage(`/partner/products/${item.id}/image`, r.assets[0].uri, r.assets[0].mimeType ?? "image/jpeg"); load(); }
            catch (e: any) { setErr(e.message); }
          }} />
          <Button kind="ghost" title="إيقاف" onPress={async () => { await api(`/partner/products/${item.id}`, { method: "DELETE" }); load(); }} />
        </Card>
      )} />
  );
}
