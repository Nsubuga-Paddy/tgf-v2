import * as SecureStore from 'expo-secure-store';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

const API_BASE_URL = (process.env.EXPO_PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');
const SESSION_KEY = 'mcs.mobile.session';
type Session = { access: string; refresh: string; user: { username: string; first_name?: string } };
type Dashboard = {
  member?: { firstName?: string; fullName?: string; accountNumber?: string };
  mainAccount?: { available?: number; posted?: number; pendingWithdrawal?: number };
  myProjects?: Array<{ id: string; name: string; invested: number; status?: string }>;
};

async function request(path: string, options: { method?: string; body?: unknown; token?: string } = {}) {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method || 'GET',
      headers: {
        Accept: 'application/json',
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}),
      },
      ...(options.body ? { body: JSON.stringify(options.body) } : {}),
    });
  } catch {
    throw new Error(`Could not reach ${API_BASE_URL}. Check the server, Wi-Fi, and API address.`);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || data.non_field_errors?.[0];
    throw Object.assign(new Error(detail || `Request failed (${response.status}).`), { status: response.status });
  }
  return data;
}

function money(value?: number) {
  return `UGX ${Math.round(Number(value || 0)).toLocaleString('en-UG')}`;
}

export default function HomeScreen() {
  const [session, setSession] = useState<Session | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  async function loadDashboard(activeSession: Session) {
    try {
      const data = await request('/api/dashboard/', { token: activeSession.access });
      setDashboard(data);
    } catch (err) {
      if (err instanceof Error && 'status' in err && err.status === 401) {
        try {
          const refreshed = await request('/api/auth/token/refresh/', {
            method: 'POST',
            body: { refresh: activeSession.refresh },
          });
          const updated = { ...activeSession, access: refreshed.access };
          await SecureStore.setItemAsync(SESSION_KEY, JSON.stringify(updated));
          setSession(updated);
          setDashboard(await request('/api/dashboard/', { token: updated.access }));
          return;
        } catch {
          await SecureStore.deleteItemAsync(SESSION_KEY);
          setSession(null);
        }
      }
      throw err;
    }
  }

  useEffect(() => {
    SecureStore.getItemAsync(SESSION_KEY).then(async (saved) => {
      if (!saved) return;
      try {
        const activeSession = JSON.parse(saved) as Session;
        setSession(activeSession);
        await loadDashboard(activeSession);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not restore your session.');
      }
    }).catch(() => setError('Could not read the saved login on this device.'));
  }, []);

  async function login() {
    setError('');
    setBusy(true);
    try {
      const result = await request('/api/auth/login/', {
        method: 'POST',
        body: { username: username.trim(), password },
      });
      const nextSession: Session = result;
      await SecureStore.setItemAsync(SESSION_KEY, JSON.stringify(nextSession));
      setSession(nextSession);
      setPassword('');
      await loadDashboard(nextSession);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  async function refreshDashboard() {
    if (!session) return;
    setRefreshing(true);
    setError('');
    try {
      await loadDashboard(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not refresh the dashboard.');
    } finally {
      setRefreshing(false);
    }
  }

  async function logout() {
    if (session) {
      try {
        await request('/api/auth/logout/', { method: 'POST', body: { refresh: session.refresh } });
      } catch {
        // Always clear the device session, even if the server is offline.
      }
    }
    await SecureStore.deleteItemAsync(SESSION_KEY);
    setSession(null);
    setDashboard(null);
  }

  if (session && dashboard) {
    const member = dashboard.member || {};
    const main = dashboard.mainAccount || {};
    const projects = dashboard.myProjects || [];
    return (
      <SafeAreaView style={styles.safeArea}>
        <StatusBar style="dark" />
        <ScrollView contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refreshDashboard} tintColor="#176b58" />}>
          <View style={styles.header}>
            <View><Text style={styles.eyebrow}>MUSHANA COOPERATIVE</Text><Text style={styles.heading}>Dashboard</Text></View>
            <Pressable onPress={logout} accessibilityRole="button"><Text style={styles.logout}>Log out</Text></Pressable>
          </View>
          <View style={styles.welcomeCard}>
            <Text style={styles.welcomeLabel}>WELCOME BACK</Text>
            <Text style={styles.memberName}>{member.firstName || member.fullName || session.user.username}</Text>
            {!!member.accountNumber && <Text style={styles.account}>Account {member.accountNumber}</Text>}
          </View>
          <Text style={styles.sectionTitle}>Main account</Text>
          <View style={styles.balanceCard}>
            <Text style={styles.balanceLabel}>AVAILABLE BALANCE</Text>
            <Text style={styles.balance}>{money(main.available)}</Text>
            <View style={styles.balanceDivider} />
            <View style={styles.balanceRow}><Text style={styles.subtle}>Posted balance</Text><Text style={styles.balanceDetail}>{money(main.posted)}</Text></View>
            {!!main.pendingWithdrawal && <View style={styles.balanceRow}><Text style={styles.subtle}>Pending withdrawal</Text><Text style={styles.balanceDetail}>{money(main.pendingWithdrawal)}</Text></View>}
          </View>
          <Text style={styles.sectionTitle}>My projects</Text>
          {projects.length ? projects.map((project) => (
            <View key={project.id} style={styles.projectCard}>
              <View style={styles.projectTop}><Text style={styles.projectName}>{project.name}</Text><Text style={styles.projectStatus}>{project.status || 'Active'}</Text></View>
              <Text style={styles.projectAmount}>{money(project.invested)}</Text>
              <Text style={styles.subtle}>Invested</Text>
            </View>
          )) : <View style={styles.emptyCard}><Text style={styles.subtle}>Your project details will appear here.</Text></View>}
          <Text style={styles.footer}>Pull down to refresh your account details.</Text>
        </ScrollView>
        {!!error && <Text style={styles.inlineError}>{error}</Text>}
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar style="dark" />
      <KeyboardAvoidingView style={styles.keyboard} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.loginContent} keyboardShouldPersistTaps="handled">
          <View style={styles.brandMark}><Text style={styles.brandMarkText}>M</Text></View>
          <Text style={styles.eyebrow}>MUSHANA COOPERATIVE SOCIETY</Text>
          <Text style={styles.loginHeading}>Your cooperative, close at hand.</Text>
          <Text style={styles.loginIntro}>Sign in to see your account and savings.</Text>
          <View style={styles.form}>
            <Text style={styles.inputLabel}>Username</Text>
            <TextInput value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} textContentType="username" placeholder="Enter your username" placeholderTextColor="#81918b" style={styles.input} returnKeyType="next" />
            <Text style={[styles.inputLabel, styles.passwordLabel]}>Password</Text>
            <TextInput value={password} onChangeText={setPassword} secureTextEntry textContentType="password" placeholder="Enter your password" placeholderTextColor="#81918b" style={styles.input} onSubmitEditing={login} returnKeyType="go" />
            {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
            <Pressable onPress={login} disabled={busy || !username.trim() || !password} style={({ pressed }) => [styles.loginButton, (busy || !username.trim() || !password) && styles.disabledButton, pressed && styles.pressed]}>
              {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.loginButtonText}>Sign in</Text>}
            </Pressable>
          </View>
          <Text style={styles.loginFooter}>Secure access to your member account</Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: '#f5f8f6' },
  keyboard: { flex: 1 },
  content: { padding: 22, paddingBottom: 40 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingTop: 16, marginBottom: 24 },
  eyebrow: { color: '#176b58', fontSize: 11, fontWeight: '800', letterSpacing: 1.2 },
  heading: { color: '#17332c', fontSize: 31, fontWeight: '800', marginTop: 6 },
  logout: { color: '#176b58', fontWeight: '700', padding: 10 },
  welcomeCard: { backgroundColor: '#e4f1eb', borderRadius: 20, padding: 22, marginBottom: 26 },
  welcomeLabel: { color: '#52786c', fontSize: 11, fontWeight: '800', letterSpacing: 1 },
  memberName: { color: '#17332c', fontSize: 25, fontWeight: '800', marginTop: 8 },
  account: { color: '#52786c', fontSize: 13, marginTop: 6 },
  sectionTitle: { color: '#17332c', fontSize: 18, fontWeight: '800', marginBottom: 12 },
  balanceCard: { backgroundColor: '#176b58', borderRadius: 20, padding: 22, marginBottom: 26 },
  balanceLabel: { color: '#c5e1d6', fontSize: 11, fontWeight: '800', letterSpacing: 1 },
  balance: { color: '#fff', fontSize: 30, fontWeight: '800', marginTop: 8 },
  balanceDivider: { height: 1, backgroundColor: '#ffffff38', marginVertical: 18 },
  balanceRow: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 7 },
  subtle: { color: '#72847d', fontSize: 13 },
  balanceDetail: { color: '#fff', fontSize: 13, fontWeight: '700' },
  projectCard: { backgroundColor: '#fff', borderColor: '#e7eeea', borderWidth: 1, borderRadius: 16, padding: 17, marginBottom: 10 },
  projectTop: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  projectName: { flex: 1, color: '#17332c', fontSize: 15, fontWeight: '700' },
  projectStatus: { color: '#176b58', fontSize: 12, fontWeight: '700' },
  projectAmount: { color: '#17332c', fontSize: 21, fontWeight: '800', marginTop: 15 },
  emptyCard: { backgroundColor: '#fff', borderRadius: 16, padding: 18, borderColor: '#e7eeea', borderWidth: 1 },
  footer: { color: '#81918b', textAlign: 'center', fontSize: 12, marginTop: 22 },
  inlineError: { color: '#9e342b', paddingHorizontal: 22, paddingBottom: 12 },
  loginContent: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 26, paddingVertical: 36 },
  brandMark: { width: 54, height: 54, borderRadius: 17, backgroundColor: '#176b58', alignItems: 'center', justifyContent: 'center', marginBottom: 24 },
  brandMarkText: { color: '#fff', fontSize: 29, fontWeight: '900' },
  loginHeading: { color: '#17332c', fontSize: 34, lineHeight: 40, fontWeight: '800', marginTop: 12, maxWidth: 350 },
  loginIntro: { color: '#71827b', fontSize: 15, lineHeight: 22, marginTop: 12 },
  form: { marginTop: 34 },
  inputLabel: { color: '#29463d', fontSize: 13, fontWeight: '700', marginBottom: 8 },
  passwordLabel: { marginTop: 18 },
  input: { minHeight: 54, borderColor: '#dbe5df', borderWidth: 1, borderRadius: 13, paddingHorizontal: 15, color: '#17332c', backgroundColor: '#fff', fontSize: 15 },
  error: { color: '#9e342b', fontSize: 13, lineHeight: 19, marginTop: 14 },
  loginButton: { minHeight: 54, borderRadius: 13, backgroundColor: '#176b58', alignItems: 'center', justifyContent: 'center', marginTop: 24 },
  disabledButton: { opacity: 0.5 },
  pressed: { opacity: 0.82 },
  loginButtonText: { color: '#fff', fontSize: 16, fontWeight: '800' },
  loginFooter: { color: '#81918b', textAlign: 'center', fontSize: 12, marginTop: 28 },
});
