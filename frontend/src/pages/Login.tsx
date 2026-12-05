import { Button, Center, Paper, PasswordInput, Stack, TextInput, Title } from "@mantine/core";

import { useSend } from "../api";

export function Login() {
  const send = useSend();
  return (
    <Center h="100vh" p="md">
      <Paper withBorder p="lg" w={340}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send.mutate({
              path: "/login",
              body: Object.fromEntries(new FormData(e.currentTarget)),
            });
          }}
        >
          <Stack>
            <Title order={1} size="h3">
              Job hunter
            </Title>
            <TextInput name="username" label="Username" autoComplete="username" required />
            <PasswordInput
              name="password"
              label="Password"
              autoComplete="current-password"
              required
            />
            <Button type="submit" loading={send.isPending}>
              Log in
            </Button>
          </Stack>
        </form>
      </Paper>
    </Center>
  );
}
