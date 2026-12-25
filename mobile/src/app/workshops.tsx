import { router } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, View } from "react-native";
import { api } from "../lib/api";
import { Card, Chip, Input, Screen, T } from "../components/ui";
import { DiagnosisCard } from "./(tabs)/home";

type Cat = { id: number; name: string; icon: string };
type Svc = { id: number; name: string; description: string };

export default function Workshops() {
  const [roots, setRoots] = useState<Cat[]>([]);
  const [root, setRoot] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [svcs, setSvcs] = useState<Svc[]>([]);

  useEffect(() => { api<Cat[]>("/categories").then(setRoots); }, []);
  useEffect(() => {
    const load = async () => {
      if (q.length >= 2) return setSvcs(await api<Svc[]>("/services", { query: { q } }));
      if (!root) return setSvcs([]);
      const leaves = await api<Cat[]>("/categories", { query: { parent_id: root } });
      const lists = await Promise.all(leaves.map((l) => api<Svc[]>("/services", { query: { category_id: l.id } })));
      setSvcs(lists.flat());
    };
    load();
  }, [root, q]);

  return (
    <Screen>
      <Input placeholder="ابحث عن خدمة (مثلاً رديتر)" value={q} onChangeText={setQ} />
      <View style={{ flexDirection: "row", flexWrap: "wrap", marginBottom: 8 }}>
        {roots.map((c) => <Chip key={c.id} label={`${c.icon} ${c.name}`} on={root === c.id} onPress={() => { setQ(""); setRoot(c.id); }} />)}
      </View>
      <FlatList data={svcs} keyExtractor={(s) => String(s.id)}
        ListEmptyComponent={<><T muted>اختر قسم أو ابحث عن خدمة</T><DiagnosisCard /></>}
        renderItem={({ item }) => (
          <Card onPress={() => router.push({ pathname: "/service/[id]", params: { id: item.id, name: item.name } })}>
            <T bold>{item.name}</T><T muted>{item.description}</T>
          </Card>
        )} />
    </Screen>
  );
}
