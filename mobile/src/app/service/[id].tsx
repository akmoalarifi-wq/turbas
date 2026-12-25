import { router, Stack, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, View } from "react-native";
import { api, sar } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Card, Chip, ErrorText, Loading, Screen, T } from "../../components/ui";
import { ProviderLine, type Provider } from "../../components/provider";

type Offer = { id: number; service_name: string; price: number; duration_days: number; warranty_days: number;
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
        <Chip label="المناسب لسيارتي" on={mine} onPress={() => setMine(!mine)} />
      </View>
      {diagnosis === "1" && <Card><T>اختر ورشة للفحص، وبالخطوة الجاية اكتب وش تحس فيه بالسيارة. بعد الفحص الورشة تعطيك العطل وسعر الإصلاح، وتقدر توافق أو ترفض.</T></Card>}
      <ErrorText msg={err} />
      {!offers ? <Loading /> : (
        <FlatList data={offers} keyExtractor={(o) => String(o.id)}
          ListEmptyComponent={<T muted>ما فيه أسعار لهالخدمة بهالمنطقة للحين</T>}
          renderItem={({ item: o }) => (
            <Card onPress={() => router.push({ pathname: "/order/new", params: { offer_id: o.id, title: o.service_name, price: o.price, diagnosis: diagnosis ?? "" } })}>
              <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
                <T bold>{sar(o.price)}</T>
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
