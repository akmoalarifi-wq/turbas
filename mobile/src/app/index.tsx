import { Redirect } from "expo-router";
import { useAuth } from "../lib/auth";
import { IS_PARTNER_APP } from "../lib/variant";
import { Loading } from "../components/ui";

export default function Index() {
  const { ready, me, partner } = useAuth();
  if (!ready) return <Loading />;
  if (IS_PARTNER_APP) return <Redirect href={partner ? "/partner" : "/login"} />;
  if (!me) return <Redirect href="/login" />;
  if (!me.has_car) return <Redirect href="/car-setup" />;
  return <Redirect href="/home" />;
}
