import { AppShell, Burger, Button, Center, Group, Loader, NavLink, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { Link, Route, Routes, useLocation } from "react-router";

import { type Account, useApi, useSend } from "./api";
import { Companies } from "./pages/Companies";
import { Job } from "./pages/Job";
import { Jobs } from "./pages/Jobs";
import { Login } from "./pages/Login";
import { Profile } from "./pages/Profile";
import { Prompts } from "./pages/Prompts";
import { Runs } from "./pages/Runs";
import { Schedules } from "./pages/Schedules";

const PAGES = [
  { path: "/", label: "Jobs" },
  { path: "/prompts", label: "Prompts" },
  { path: "/schedules", label: "Schedules" },
  { path: "/runs", label: "Runs" },
  { path: "/companies", label: "Companies" },
  { path: "/profile", label: "Profile" },
];

export function App() {
  const account = useApi<Account>("/account");
  const send = useSend();
  const { pathname } = useLocation();
  const [menuOpen, menu] = useDisclosure();

  if (account.isPending) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (account.isError) return <Login />;

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 200, breakpoint: "sm", collapsed: { mobile: !menuOpen } }}
      padding="md"
    >
      <AppShell.Header>
        <Group h="100%" px="md">
          <Burger opened={menuOpen} onClick={menu.toggle} hiddenFrom="sm" aria-label="Menu" />
          <Title order={1} size="h4" flex={1}>
            Job hunter
          </Title>
          <Button variant="subtle" size="xs" onClick={() => send.mutate({ path: "/logout" })}>
            Log out
          </Button>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        {PAGES.map((page) => (
          <NavLink
            key={page.path}
            component={Link}
            to={page.path}
            label={page.label}
            active={page.path === "/" ? /^\/(jobs|$)/.test(pathname) : pathname === page.path}
            onClick={menu.close}
          />
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        <Routes>
          <Route path="/jobs/:id" element={<Job />} />
          <Route path="/prompts" element={<Prompts />} />
          <Route path="/schedules" element={<Schedules />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/companies" element={<Companies />} />
          <Route path="/profile" element={<Profile account={account.data} />} />
          <Route path="*" element={<Jobs />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
