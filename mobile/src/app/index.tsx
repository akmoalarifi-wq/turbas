import { Redirect } from "expo-router";
import { useAuth } from "../lib/auth";
import { IS_PARTNER_APP } from "../lib/variant";
import { Button, Loading, Screen, T } from "../components/ui";

export default function Index() {
  const { ready, offline, me, partner, refresh } = useAuth();
  if (!ready) return <Loading />;
  if (offline && !me && !partner) {
    return (
      <Screen>
        <T bold>ما قدرنا نتصل بترباس</T>
        <T muted>شيك على النت وجرب مرة ثانية. دخولك محفوظ.</T>
        <Button title="جرب مرة ثانية" onPress={refresh} />
      </Screen>
    );
  }
  if (IS_PARTNER_APP) return <Redirect href={partner ? "/partner" : "/login"} />;
  if (!me) return <Redirect href="/login" />;
  if (!me.has_car) return <Redirect href="/car-setup" />;
  return <Redirect href="/home" />;
}
