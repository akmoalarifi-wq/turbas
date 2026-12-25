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
type Car = { id: number; brand_id: number; model_id: number; generation_id: number | null };

export default function Products() {
  const { kind } = useLocalSearchParams<{ kind: string }>();
  const { areaId } = useAuth();
  const [ref, setRef] = useState<Ref | null>(null);
  const [car, setCar] = useState<Car | null>(null);
  const [mine, setMine] = useState(kind === "parts");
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
    api<Car[]>("/me/cars").then((c) => setCar(c[0] ?? null));
  }, []);
  // again each time the list shows, so a price the shop just changed isn't the old one
  useFocusEffect(useCallback(() => {
    const [w, rest] = size ? size.split("/") : [undefined, undefined];
    const [a, r] = rest ? rest.split("R") : [undefined, undefined];
    api<Product[]>("/products", { query: {
      kind, area_id: areaId, brand, q: q.length >= 2 ? q : undefined, sort,
      tire_width: w, tire_aspect: a, tire_rim: r, battery_ah: ah, viscosity: visc,
      car_brand_id: mine ? car?.brand_id : undefined, car_model_id: mine ? car?.model_id : undefined,
      car_generation_id: mine ? car?.generation_id : undefined,
    } }).then(setItems).catch((e) => setErr(e.message));
  }, [kind, areaId, brand, size, ah, visc, q, sort, mine, car]));

  const brands = !ref ? [] : kind === "tires" ? ref.tire_brands : kind === "batteries" ? ref.battery_brands : kind === "oils" ? ref.oil_brands : [];
  const row = (children: React.ReactNode) => <ScrollView horizontal showsHorizontalScrollIndicator={false}><View style={{ flexDirection: "row" }}>{children}</View></ScrollView>;

  return (
    <Screen>
      <Stack.Screen options={{ title: TITLES[kind] ?? "المنتجات" }} />
      {kind === "parts" && <Input placeholder="اسم القطعة أو رقمها" value={q} onChangeText={setQ} />}
      {row(<>
        <Chip label="المناسب لسيارتي" on={mine} onPress={() => setMine(!mine)} />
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
            <Card onPress={() => router.push({ pathname: "/order/new", params: { product_id: p.id, title: p.name, price: p.price } })}>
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
