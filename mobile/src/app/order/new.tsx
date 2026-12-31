import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ScrollView, View } from "react-native";
import { api, sar } from "../../lib/api";
import { Button, Card, Chip, ErrorText, Input, Screen, T, Title } from "../../components/ui";
import { useAuth } from "../../lib/auth";

const DELIVERY = [["pickup", "استلام من المحل", 0], ["to_workshop", "توصيل للورشة", 25], ["to_customer", "توصيل لموقعي", 35]] as const;
// card payments go through one payment provider once it's contracted; until then they show as coming soon
const PAY = [["cash", "كاش", true], ["wallet", "المحفظة", true], ["mada", "مدى", false], ["apple_pay", "Apple Pay", false],
  ["stc_pay", "STC Pay", false], ["tamara", "تمارا", false], ["tabby", "تابي", false]] as const;


type Reward = { reward_id: number; service_def_id: number; service_name: string; points_cost: number; points_per_sar: number; balance: number };

export default function NewOrder() {
  const p = useLocalSearchParams<{ offer_id?: string; product_id?: string; title: string; price: string; diagnosis?: string;
    service_def_id?: string; code?: string; grade?: string }>();
  const isProduct = !!p.product_id;
  const [price, setPrice] = useState(Number(p.price));
  const [grade, setGrade] = useState(p.grade ?? "");
  const [name, setName] = useState(p.title);
  const [offerId, setOfferId] = useState(p.offer_id ? Number(p.offer_id) : undefined);
  const [cars, setCars] = useState<{ id: number; label: string }[]>([]);
  const [carId, setCarId] = useState<number | null>(null);
  const [fits, setFits] = useState(true);
  const [qty, setQty] = useState(isProduct ? 1 : 1);
  const [delivery, setDelivery] = useState<string>("pickup");
  const [pay, setPay] = useState("cash");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState("");
  const [tow, setTow] = useState(false);
  type TowInfo = { fee: number; round_fee: number; hyd_fee: number; hyd_round_fee: number; max_km: number };
  const [towInfo, setTowInfo] = useState<TowInfo>({ fee: 120, round_fee: 240, hyd_fee: 200, hyd_round_fee: 400, max_km: 25 });
  useEffect(() => { api<{ tow?: TowInfo }>("/home").then((h) => h.tow && setTowInfo({ ...towInfo, ...h.tow })).catch(() => {}); }, []);
  const [towTrip, setTowTrip] = useState<"one_way" | "round">("one_way");
  const [towTruck, setTowTruck] = useState<"regular" | "hydraulic">("regular");
  const TOW_FEE = towTruck === "hydraulic" ? (towTrip === "round" ? towInfo.hyd_round_fee : towInfo.hyd_fee)
    : (towTrip === "round" ? towInfo.round_fee : towInfo.fee);
  const [towAddress, setTowAddress] = useState("");
  const { me } = useAuth();
  const company = me?.company;
  const [reward, setReward] = useState<Reward | null>(null);
  const [usePoints, setUsePoints] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api<{ id: number; label: string }[]>("/me/cars").then((cs) => { setCars(cs); setCarId(cs[0]?.id ?? null); });
  }, []);
  // a service's price depends on the car: fetch this workshop's price for the chosen car
  const loadPrice = () => {
    if (isProduct) { api<{ price: number; grade?: string; name?: string }>(`/products/${p.product_id}`)
      .then((x) => { setPrice(x.price); setGrade(x.grade ?? ""); setName(x.name ?? p.title); }).catch(() => {}); return; }
    if (!carId) return;
    setUsePoints(false);
    api<Reward[]>("/me/rewards", { query: { car_id: carId } }).then((rs) => setReward(rs.find((r) => r.service_name === p.title) ?? null));
    if (!p.service_def_id || !p.code) return;
    api<{ id: number; price: number; provider: { code: string } }[]>("/offers/for-my-car", { query: { car_id: carId, service_def_id: p.service_def_id } })
      .then((rows) => {
        const mine = rows.find((r) => r.provider.code === p.code);
        setFits(!!mine);
        if (mine) { setPrice(mine.price); setOfferId(mine.id); }
      });
  };
  useEffect(loadPrice, [carId]);

  const fee = isProduct ? (DELIVERY.find((d) => d[0] === delivery)?.[2] ?? 0) : 0;
  const total = (usePoints ? 0 : price * qty) + fee + (tow ? TOW_FEE : 0);

  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      const o = await api<{ id: number }>("/orders", { body: {
        offer_id: offerId, product_id: isProduct ? Number(p.product_id) : undefined,
        car_id: carId, quantity: qty, delivery_option: isProduct ? delivery : "pickup", payment_method: pay,
        use_points: usePoints, expected_total: Math.round(total * 100) / 100, expected_grade: isProduct ? grade : "", delivery_address: isProduct && delivery !== "pickup" ? address : "", note,
        tow, tow_trip: towTrip, tow_truck: towTruck, tow_address: tow ? towAddress : "", ...(company ? { payment_method: "company" } : {}) } });
      router.replace({ pathname: "/order/[id]", params: { id: o.id } });
    } catch (e: any) { setErr(e.message); if (e.status === 409) loadPrice(); } finally { setBusy(false); }
  };

  return (
    <Screen>
      <ScrollView>
        <Title>{name}</Title>
        {cars.length > 0 && (
          <>
            <T bold>لأي سيارة؟</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {cars.map((c) => <Chip key={c.id} label={`🚗 ${c.label}`} on={carId === c.id} onPress={() => setCarId(c.id)} />)}
              <Chip label="+ سيارة ثانية" onPress={() => router.push("/car-setup")} />
            </View>
          </>
        )}
        <Card><T>السعر: {sar(price)}{isProduct ? " للحبة" : " أجرة يد لسيارتك"}</T>
          {isProduct && !!grade && <T muted>الدرجة: {grade}</T>}
          {!isProduct && <T muted>لو احتاجت سيارتك شي زيادة (مثل برمجة أو قطعة)، الورشة ترسل لك إضافة بسعرها وأنت توافق أو ترفض.</T>}
          {!fits && <T style={{ color: "#C0392B" }}>هالورشة ما تقدم هالخدمة لهالسيارة، ارجع واختر ورشة ثانية.</T>}
        </Card>
        {isProduct && (
          <>
            <T bold>الكمية</T>
            <View style={{ flexDirection: "row" }}>
              {[1, 2, 4].map((n) => <Chip key={n} label={`${n}`} on={qty === n} onPress={() => setQty(n)} />)}
            </View>
            <T bold>التوصيل</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {DELIVERY.map(([k, label, f]) => <Chip key={k} label={f ? `${label} (+${f})` : label} on={delivery === k} onPress={() => setDelivery(k)} />)}
            </View>
            {delivery !== "pickup" && (
              <Input placeholder={delivery === "to_workshop" ? "اسم الورشة وموقعها" : "عنوانك (الحي والشارع)"} value={address}
                onChangeText={setAddress} maxLength={300} multiline />
            )}
          </>
        )}
        {!isProduct && (
          <>
            <T bold>{p.diagnosis === "1" ? "وش تحس فيه بالسيارة؟" : "ملاحظة للورشة (اختياري)"}</T>
            <Input placeholder="مثلاً: صوت طقطقة من قدام لما أدعس فرامل، أو لمبة المكينة شابة"
              value={note} onChangeText={setNote} maxLength={500} multiline />
          </>
        )}
        {reward && (() => {
          // free labor costs more points on a pricier job, so the shared fund can always pay its half
          const cost = Math.max(reward.points_cost, Math.ceil(price * reward.points_per_sar - 1e-6));
          const ok = reward.balance >= cost;
          return (
          <Card>
            <T bold>استبدل نقاطك</T>
            <T muted>أجرة اليد مجاناً مقابل {cost} نقطة · عندك {reward.balance}</T>
            <Chip label={usePoints ? "مستخدم" : ok ? "استخدم النقاط" : "نقاطك ما تكفي"} on={usePoints}
              onPress={() => ok && setUsePoints(!usePoints)} />
          </Card>
          );
        })()}
        {!isProduct && (
          <Card>
            <Chip label={tow ? "✓ أبي سطحة" : "🚚 أبي سطحة توصّل السيارة للورشة"} on={tow} onPress={() => setTow(!tow)} />
            {tow && <>
              <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
                <Chip label={`روحة بس · ${sar(towTruck === "hydraulic" ? towInfo.hyd_fee : towInfo.fee)}`} on={towTrip === "one_way"} onPress={() => setTowTrip("one_way")} />
                <Chip label={`روحة ورجعة · ${sar(towTruck === "hydraulic" ? towInfo.hyd_round_fee : towInfo.round_fee)}`} on={towTrip === "round"} onPress={() => setTowTrip("round")} />
              </View>
              <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
                <Chip label="سطحة عادية" on={towTruck === "regular"} onPress={() => setTowTruck("regular")} />
                <Chip label="سطحة هيدروليك" on={towTruck === "hydraulic"} onPress={() => setTowTruck("hydraulic")} />
              </View>
              <T muted>الهيدروليك تنزل لين الأرض، تناسب السيارة الواطية أو الرياضية، واللي كفراتها ما تمشي، أو المصدومة.</T>
              <T muted>السطحة {sar(TOW_FEE)} {towTrip === "round" ? "روحة ورجعة" : "روحة للورشة"} لين {towInfo.max_km} كم. أبعد من كذا يتفق معك فريق ترباس على السعر قبل ما تتحرك.</T>
              <Input placeholder="وين السيارة؟ (الحي والشارع)" value={towAddress} onChangeText={setTowAddress} maxLength={300} multiline />
            </>}
          </Card>
        )}
        <T bold>طريقة الدفع</T>
        {company ? (
          <Card>
            <T>يُدفع من حساب {company.name}</T>
            <T muted>لو المبلغ فوق حد الموافقة أو يتعدى ميزانية الشهر، يروح الطلب لمسؤول الشركة يوافق عليه أول.</T>
          </Card>
        ) : (
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            {PAY.map(([k, label, ready]) => <Chip key={k} label={k === "wallet" ? `${label} (${sar(me?.wallet ?? 0)})` : ready ? label : `${label} (قريباً)`}
              on={pay === k} onPress={() => ready && setPay(k)} />)}
          </View>
        )}
        <Card><T bold>الإجمالي: {sar(total)}</T><T muted>اسم الورشة ورقمها ما يظهرون، والتواصل يكون بالمحادثة داخل التطبيق</T></Card>
        <ErrorText msg={err} />
        <Button title="أرسل الطلب" onPress={submit} busy={busy}
          disabled={!carId || !fits || (tow && towAddress.trim().length < 5) || (isProduct && delivery !== "pickup" && address.trim().length < 5) || (p.diagnosis === "1" && note.trim().length < 3)} />
      </ScrollView>
    </Screen>
  );
}
