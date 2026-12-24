import { Redirect } from "expo-router";
import { useAuth } from "../lib/auth";
import { Loading } from "../components/ui";

export default function Index() {
  const { ready, me } = useAuth();
  if (!ready) return <Loading />;
  if (!me) return <Redirect href="/login" />;
  if (!me.has_car) return <Redirect href="/car-setup" />;
  return <Redirect href="/home" />;
}
