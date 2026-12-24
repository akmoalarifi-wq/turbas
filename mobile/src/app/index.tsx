import { Redirect } from "expo-router";
import { useAuth } from "../lib/auth";
import { Loading } from "../components/ui";

export default function Index() {
  const { ready, me, partner } = useAuth();
  if (!ready) return <Loading />;
  if (partner) return <Redirect href="/partner" />;
  if (!me) return <Redirect href="/login" />;
  if (!me.has_car) return <Redirect href="/car-setup" />;
  return <Redirect href="/home" />;
}
