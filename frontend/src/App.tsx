import {
  AppShell,
  Badge,
  Burger,
  Button,
  Center,
  Group,
  Loader,
  NavLink,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { Link, Route, Routes, useLocation } from "react-router";

import { type Account, ApiError, useApi, useNotifications, useSend } from "./api";
import { Companies } from "./pages/Companies";
import { Company } from "./pages/Company";
import { Job } from "./pages/Job";
import { Jobs } from "./pages/Jobs";
import { Login } from "./pages/Login";
import { Notifications } from "./pages/Notifications";
import { Profile } from "./pages/Profile";
import { Prompts } from "./pages/Prompts";
import { Runs } from "./pages/Runs";
import { Schedules } from "./pages/Schedules";
import { Statistics } from "./pages/Statistics";

const PAGES = [
  { path: "/", label: "Jobs" },
  { path: "/prompts", label: "Prompts" },
  { path: "/schedules", label: "Schedules" },
  { path: "/runs", label: "Runs" },
  { path: "/notifications", label: "Notifications" },
  { path: "/companies", label: "Companies" },
  { path: "/statistics", label: "Statistics" },
  { path: "/profile", label: "Profile" },
];

export function App() {
  const account = useApi<Account>("/account");

  if (account.isPending) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (account.error instanceof ApiError && account.error.status === 401) return <Login />;
  if (account.isError) {
    // Such as while the app is being rebuilt. Logging in again wouldn't help.
    return (
      <Center h="100vh" p="md">
        <Stack align="center">
          <Text>Can't reach the app right now: {account.error.message}</Text>
          <Button onClick={() => account.refetch()} loading={account.isFetching}>
            Try again
          </Button>
        </Stack>
      </Center>
    );
  }
  return <Shell account={account.data} />;
}

/** The pages, once logged in. */
function Shell({ account }: { account: Account }) {
  const unread = useNotifications().data?.unread ?? 0;
  const send = useSend();
  const { pathname } = useLocation();
  const [menuOpen, menu] = useDisclosure();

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
          {unread > 0 && pathname !== "/notifications" && (
            <Button component={Link} to="/notifications" variant="light" color="red" size="xs">
              {unread} unread
            </Button>
          )}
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
            rightSection={
              page.path === "/notifications" &&
              unread > 0 && (
                <Badge size="sm" color="red" circle={unread < 10}>
                  {unread}
                </Badge>
              )
            }
            active={
              page.path === "/"
                ? /^\/(jobs|$)/.test(pathname)
                : pathname === page.path || pathname.startsWith(`${page.path}/`)
            }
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
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/companies" element={<Companies />} />
          <Route path="/companies/:key" element={<Company />} />
          <Route path="/statistics" element={<Statistics />} />
          <Route path="/profile" element={<Profile account={account} />} />
          <Route path="*" element={<Jobs />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
