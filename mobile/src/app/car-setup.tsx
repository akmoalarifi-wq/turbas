import { router } from "expo-router";
import { useEffect, useState } from "react";
import { ScrollView, View } from "react-native";
import { api, FUELS } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Button, Chip, ErrorText, Input, Screen, T, Title } from "../components/ui";

type Opt = { id: number; name_ar?: string; label?: string; year_from?: number; year_to?: number };

export default function CarSetup() {
  const { refresh } = useAuth();
  const [brands, setBrands] = useState<Opt[]>([]);
  const [models, setModels] = useState<Opt[]>([]);
  const [gens, setGens] = useState<Opt[]>([]);
  const [brand, setBrand] = useState<number | null>(null);
  const [model, setModel] = useState<number | null>(null);
  const [gen, setGen] = useState<Opt | null>(null);
  const [year, setYear] = useState("");
  const [cyl, setCyl] = useState<number | null>(null);
  const [fuel, setFuel] = useState("petrol");
  const [color, setColor] = useState("");
  const [plate, setPlate] = useState("");
  // "سيارتي مو موجودة": the make or the model isn't in our list, so they type it
  const [noBrand, setNoBrand] = useState(false);
  const [noModel, setNoModel] = useState(false);
  const [customMake, setCustomMake] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [find, setFind] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api<Opt[]>("/vehicles/brands").then(setBrands); }, []);
  useEffect(() => {
    setModel(null); setGen(null); setModels([]); setNoModel(false); setFind("");
    if (brand) api<Opt[]>("/vehicles/models", { query: { brand_id: brand } }).then(setModels);
  }, [brand]);
  useEffect(() => {
    setGen(null); setGens([]);
    if (model) api<Opt[]>("/vehicles/generations", { query: { model_id: model } }).then(setGens);
  }, [model]);

  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const unlisted = noBrand || noModel;
      await api("/me/cars", { body: { brand_id: noBrand ? null : brand, model_id: unlisted ? null : model,
        generation_id: unlisted ? null : gen?.id ?? null, custom_make: noBrand ? customMake : "",
        custom_model: unlisted ? customModel : "", year: Number(year), cylinders: cyl, fuel, color, plate, is_default: true } });
      await refresh();
      if (router.canGoBack()) router.back(); else router.replace("/home");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const unlisted = noBrand || noModel;
  const picked = unlisted ? (noBrand ? customMake.trim().length >= 2 : !!brand) && customModel.trim().length >= 1 : !!brand && !!model;
  const yearOk = gen && !unlisted ? Number(year) >= (gen.year_from ?? 0) && Number(year) <= (gen.year_to ?? 9999) : year.length === 4;
  return (
    <Screen>
      <ScrollView>
        <Title>سجّل سيارتك</Title>
        <T muted>نحتاجها عشان نعرض لك الخدمات والقطع اللي تناسبها</T>
        <T bold>الماركة</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {brands.map((b) => <Chip key={b.id} label={b.name_ar!} on={!noBrand && brand === b.id}
            onPress={() => { setNoBrand(false); setBrand(b.id); }} />)}
          <Chip label="ماركتي مو موجودة" on={noBrand} onPress={() => { setNoBrand(true); setBrand(null); setNoModel(true); }} />
        </View>
        {noBrand && <Input placeholder="اكتب الماركة" value={customMake} onChangeText={setCustomMake} maxLength={40} />}
        {models.length > 0 && !noBrand && (
          <>
            <T bold>الموديل</T>
            {models.length > 12 && <Input placeholder="ابحث عن الموديل" value={find} onChangeText={setFind} maxLength={30} />}
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {models.filter((m) => !find.trim() || `${m.name_ar} ${(m as any).name_en ?? ""}`.toLowerCase().includes(find.trim().toLowerCase()))
                .map((m) => <Chip key={m.id} label={m.name_ar!} on={!noModel && model === m.id}
                  onPress={() => { setNoModel(false); setModel(m.id); }} />)}
              <Chip label="سيارتي مو موجودة" on={noModel} onPress={() => { setNoModel(true); setModel(null); }} />
            </View>
          </>
        )}
        {(noBrand || noModel) && (
          <>
            <Input placeholder="اكتب الموديل" value={customModel} onChangeText={setCustomModel} maxLength={40} />
            <T muted>نضيفها للقائمة قريب. لين ذاك نعرض لك الأسعار العامة، وما نقدر نأكد لك وش يناسبها من القطع والكفرات.</T>
          </>
        )}
        {gens.length > 0 && !noModel && <T bold>الجيل</T>}
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {!noModel && gens.map((g) => <Chip key={g.id} label={g.label!} on={gen?.id === g.id} onPress={() => setGen(g)} />)}
        </View>
        <Input placeholder="سنة الصنع" keyboardType="number-pad" maxLength={4} value={year} onChangeText={setYear} />
        <T bold>الوقود</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {Object.entries(FUELS).map(([k, v]) => <Chip key={k} label={v} on={fuel === k}
            onPress={() => { setFuel(k); if (k === "electric") setCyl(0); else if (cyl === 0) setCyl(null); }} />)}
        </View>
        {fuel !== "electric" && (
          <>
            <T bold>السلندرات</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {[3, 4, 5, 6, 8, 10, 12].map((n) => <Chip key={n} label={`${n}`} on={cyl === n} onPress={() => setCyl(n)} />)}
            </View>
          </>
        )}
        <Input placeholder="اللون" value={color} onChangeText={setColor} maxLength={30} />
        <Input placeholder="رقم اللوحة (اختياري، مفيد للشركات)" value={plate} onChangeText={setPlate} maxLength={20} />
        <ErrorText msg={err} />
        <Button title="حفظ" onPress={save} busy={busy} disabled={!picked || !yearOk || cyl === null} />
      </ScrollView>
    </Screen>
  );
}
