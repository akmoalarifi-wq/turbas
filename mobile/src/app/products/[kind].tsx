import { router, Stack, useFocusEffect, useLocalSearchParams } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { FlatList, Image, ScrollView, View } from "react-native";
import { api, mediaUrl, sar } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Card, Chip, ErrorText, Input, Loading, Screen, T } from "../../components/ui";
import { ProviderLine, type Provider } from "../../components/provider";

const TITLES: Record<string, string> = { parts: "قطع غيار", tires: "كفرات", batteries: "بطاريات", oils: "زيوت" };
type Product = { id: number; name: string; brand: string; grade: string; price: number; warranty_days: number;
  tire_size: string | null; battery_ah: number | null; viscosity: string | null; image_url: string | null; provider: Provider };
type Ref = { tire_brands: string[]; battery_brands: string[]; oil_brands: string[]; oil_viscosities: string[];
  tire_sizes: string[]; battery_ah: number[] };
type Fit = { listed: boolean; battery_group: string; battery_ah: number | null; battery_confirmed: boolean;
  battery_from_owner: boolean; tire_sizes: string[]; tire_confirmed: boolean };
type Car = { id: number; label: string; brand_id: number | null; model_id: number | null; generation_id: number | null;
  is_default?: boolean; fit: Fit | null };

export default function Products() {
  const { kind } = useLocalSearchParams<{ kind: string }>();
  const { areaId } = useAuth();
  const [ref, setRef] = useState<Ref | null>(null);
  const [car, setCar] = useState<Car | null>(null);
  // "المناسب لسيارتي" is on by default once a car is chosen; oils have none, the customer picks the viscosity
  const [mine, setMine] = useState(kind !== "oils");
  const [savingAh, setSavingAh] = useState(false);
  const [brand, setBrand] = useState<string | null>(null);
  const [size, setSize] = useState<string | null>(null);
  const [ah, setAh] = useState<number | null>(null);
  const [visc, setVisc] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("price_asc");
  const [items, setItems] = useState<Product[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api<Ref>("/reference").then(setRef);
    api<Car[]>("/me/cars").then((c) => setCar(c.find((x) => x.is_default) ?? c[0] ?? null));
  }, []);
  // again each time the list shows, so a price the shop just changed isn't the old one
  useFocusEffect(useCallback(() => {
    const [w, rest] = size ? size.split("/") : [undefined, undefined];
    const [a, r] = rest ? rest.split("R") : [undefined, undefined];
    api<Product[]>("/products", { query: {
      kind, area_id: areaId, brand, q: q.length >= 2 ? q : undefined, sort,
      tire_width: w, tire_aspect: a, tire_rim: r, battery_ah: ah, viscosity: visc,
      ...fitQuery(),
    } }).then(setItems).catch((e) => setErr(e.message));
  }, [kind, areaId, brand, size, ah, visc, q, sort, mine, car]));

  function fitQuery(): Record<string, any> {
    const f = car?.fit;
    if (!mine || !car || !f || kind === "oils") return {};
    if (kind === "parts") return f.listed ? { car_brand_id: car.brand_id, car_model_id: car.model_id,
      car_generation_id: car.generation_id ?? (f as any).generation_id ?? undefined, fit_only: true } : {};
    if (kind === "tires") return f.tire_confirmed && !size ? { tire_sizes: f.tire_sizes.join(",") } : {};
    if (kind === "batteries") return f.battery_confirmed ? { battery_group: f.battery_group, car_battery_ah: f.battery_ah ?? undefined }
      : f.battery_ah && !ah ? { car_battery_ah: f.battery_ah } : {};
    return {};
  }
  const saveAh = async (n: number) => {
    if (!car) return;
    setSavingAh(true);
    try {
      const r = await api<{ fit: Fit }>(`/me/cars/${car.id}/battery`, { method: "PUT", body: { battery_ah: n } });
      setCar({ ...car, fit: r.fit });
    } catch (e: any) { setErr(e.message); } finally { setSavingAh(false); }
  };
  // what "المناسب لسيارتي" can and can't promise for this car, said plainly
  const fitNote = (() => {
    const f = car?.fit;
    if (!car || !f) return null;
    if (!f.listed) return "سيارتك مو بقائمتنا للحين، فما نقدر نأكد وش يناسبها. نعرض لك كل المنتجات.";
    if (kind === "parts") return "نعرض القطع اللي حددها المحل إنها تركب على سيارتك.";
    if (kind === "tires") return f.tire_confirmed ? `مقاسات المصنع لسيارتك: ${f.tire_sizes.join("، ")}`
      : "ما عندنا مقاس مؤكد لكفرات سيارتك. شوف المقاس المكتوب على جنب كفرك واختره تحت.";
    if (kind === "batteries") return f.battery_confirmed ? `مقاس بطارية سيارتك: ${f.battery_group || `${f.battery_ah} أمبير`}`
      : f.battery_ah ? `حسب بطاريتك الحالية: ${f.battery_ah} أمبير` : "ما عندنا مقاس مؤكد لبطارية سيارتك. اختر الأمبير المكتوب على بطاريتك الحالية ونحفظه لسيارتك.";
    return null;
  })();
  const brands = !ref ? [] : kind === "tires" ? ref.tire_brands : kind === "batteries" ? ref.battery_brands : kind === "oils" ? ref.oil_brands : [];
  const row = (children: React.ReactNode) => <ScrollView horizontal showsHorizontalScrollIndicator={false}><View style={{ flexDirection: "row" }}>{children}</View></ScrollView>;

  return (
    <Screen>
      <Stack.Screen options={{ title: TITLES[kind] ?? "المنتجات" }} />
      {kind === "parts" && <Input placeholder="اسم القطعة أو رقمها" value={q} onChangeText={setQ} />}
      {kind !== "oils" && car && (
        <Card>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
            <View style={{ flex: 1 }}><T bold>المناسب لسيارتي</T><T muted>{car.label}</T></View>
            <Chip label={mine ? "مفعّل" : "متوقف"} on={mine} onPress={() => setMine(!mine)} />
          </View>
          {mine && !!fitNote && <T muted>{fitNote}</T>}
          {mine && kind === "batteries" && !!car.fit && !car.fit.battery_confirmed && ref && (
            row(ref.battery_ah.map((n) => <Chip key={n} label={`${n} أمبير`} on={car.fit?.battery_ah === n}
              onPress={() => !savingAh && saveAh(n)} />))
          )}
        </Card>
      )}
      {kind === "oils" && <T muted>اختر اللزوجة اللي تناسبك، أو اسأل الورشة.</T>}
      {row(<>
        <Chip label="الأرخص" on={sort === "price_asc"} onPress={() => setSort("price_asc")} />
        <Chip label="الأعلى تقييم" on={sort === "rating_desc"} onPress={() => setSort("rating_desc")} />
      </>)}
      {brands.length > 0 && row(brands.map((b) => <Chip key={b} label={b} on={brand === b} onPress={() => setBrand(brand === b ? null : b)} />))}
      {kind === "tires" && ref && row(ref.tire_sizes.map((s) => <Chip key={s} label={s} on={size === s} onPress={() => setSize(size === s ? null : s)} />))}
      {kind === "batteries" && ref && row(ref.battery_ah.map((n) => <Chip key={n} label={`${n} أمبير`} on={ah === n} onPress={() => setAh(ah === n ? null : n)} />))}
      {kind === "oils" && ref && row(ref.oil_viscosities.map((v) => <Chip key={v} label={v} on={visc === v} onPress={() => setVisc(visc === v ? null : v)} />))}
      <ErrorText msg={err} />
      {!items ? <Loading /> : (
        <FlatList data={items} keyExtractor={(p) => String(p.id)} style={{ marginTop: 8 }}
          ListEmptyComponent={<T muted>ما لقينا منتجات بهالفلاتر</T>}
          renderItem={({ item: p }) => (
            <Card onPress={() => router.push({ pathname: "/order/new", params: { product_id: p.id, title: p.name, price: p.price, grade: p.grade } })}>
              <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
                {!!p.image_url && <Image source={{ uri: mediaUrl(p.image_url)! }} style={{ width: 64, height: 64, borderRadius: 8, marginLeft: 8 }} />}
                <View style={{ flex: 1 }}><T bold>{p.name}</T></View><T bold>{sar(p.price)}</T>
              </View>
              <T muted>{[p.brand, p.grade, p.tire_size, p.battery_ah && `${p.battery_ah} أمبير`, p.viscosity,
                p.warranty_days ? `ضمان ${p.warranty_days} يوم` : null].filter(Boolean).join(" · ")}</T>
              <ProviderLine p={p.provider} />
            </Card>
          )} />
      )}
    </Screen>
  );
}
