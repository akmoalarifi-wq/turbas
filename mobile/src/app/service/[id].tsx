import { router, Stack, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, View } from "react-native";
import { api, sar } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, Card, Chip, ErrorText, Loading, Screen, T } from "../../components/ui";
import { ProviderLine, type Provider } from "../../components/provider";

type Offer = { id: number; service_def_id: number; service_name: string; price: number; price_from: boolean; for_car: boolean; duration_days: number; warranty_days: number;
  includes: string; excludes: string; provider: Provider };

const SORTS = [["price_asc", "الأرخص"], ["price_desc", "الأغلى"], ["rating_desc", "الأعلى تقييم"], ["rating_asc", "الأقل تقييم"]];

export default function ServiceOffers() {
  const { id, name, diagnosis } = useLocalSearchParams<{ id: string; name: string; diagnosis?: string }>();
  const { areaId } = useAuth();
  const [sort, setSort] = useState("price_asc");
  const [mine, setMine] = useState(true);
  const [carId, setCarId] = useState<number | null>(null);
  const [offers, setOffers] = useState<Offer[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { api<{ id: number; is_default: boolean }[]>("/me/cars").then((c) => setCarId(c[0]?.id ?? null)); }, []);
  useEffect(() => {
    setOffers(null);
    const query = { service_def_id: id, area_id: areaId, sort };
    (mine && carId ? api<Offer[]>("/offers/for-my-car", { query: { ...query, car_id: carId } }) : api<Offer[]>("/offers", { query }))
      .then(setOffers).catch((e) => setErr(e.message));
  }, [id, sort, mine, carId, areaId]);

  return (
    <Screen>
      <Stack.Screen options={{ title: name ?? "الأسعار" }} />
      <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
        {SORTS.map(([k, v]) => <Chip key={k} label={v} on={sort === k} onPress={() => setSort(k)} />)}
        <Chip label="أسعار سيارتي" on={mine} onPress={() => setMine(!mine)} />
      </View>
      {!mine && <T muted>"من" يعني السعر يختلف حسب السيارة. فعّل "أسعار سيارتي" عشان تشوف السعر بالضبط.</T>}
      {diagnosis === "1" && <Card><T>اختر ورشة للفحص، وبالخطوة الجاية اكتب وش تحس فيه بالسيارة. بعد الفحص الورشة تعطيك العطل وسعر الإصلاح، وتقدر توافق أو ترفض.</T></Card>}
      <ErrorText msg={err} />
      {!!offers && offers.length > 1 && (
        <Button title="⭐ اختر لي أفضل ورشة" onPress={() => {
          // highest rated (Terbas reviews, then Google), cheaper wins a tie
          const score = (o: Offer) => o.provider.app_rating ?? o.provider.google_rating ?? 0;
          const best = [...offers].sort((a, b) => score(b) - score(a) || a.price - b.price)[0];
          router.push({ pathname: "/order/new", params: { offer_id: best.id, title: best.service_name, price: best.price,
            diagnosis: diagnosis ?? "", service_def_id: best.service_def_id, code: best.provider.code } });
        }} />
      )}
      {!offers ? <Loading /> : (
        <FlatList data={offers} keyExtractor={(o) => String(o.id)}
          ListEmptyComponent={<T muted>ما فيه أسعار لهالخدمة بهالمنطقة للحين</T>}
          renderItem={({ item: o }) => (
            <Card onPress={() => router.push({ pathname: "/order/new", params: { offer_id: o.id, title: o.service_name, price: o.price, diagnosis: diagnosis ?? "",
              service_def_id: o.service_def_id, code: o.provider.code } })}>
              <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
                <T bold>{o.price_from ? `من ${sar(o.price)}` : sar(o.price)}{o.for_car ? " لسيارتك" : ""}</T>
                <T muted>{o.duration_days} يوم · ضمان {o.warranty_days} يوم</T>
              </View>
              <ProviderLine p={o.provider} />
              {o.provider.warranty_honored_pct !== null && <T muted>التزام بالضمان {o.provider.warranty_honored_pct}%</T>}
              {!!o.includes && <T muted>يشمل: {o.includes}</T>}
              {!!o.excludes && <T muted>لا يشمل: {o.excludes}</T>}
            </Card>
          )} />
      )}
    </Screen>
  );
}
