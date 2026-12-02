import { CustomRoutes, Resource } from "ra-core"
import { Route } from "react-router-dom"
import { Archive, FileClock, KeyRound, Plug, ShieldAlert } from "lucide-react"
import { Admin } from "@/components/admin"
import { authProvider, dataProvider } from "@/lib/api"
import { Dashboard } from "@/pages/dashboard"
import { AuditList, FindingList } from "@/pages/findings"
import { VaultList } from "@/pages/vault"
import { AccessList } from "@/pages/access"
import { ConnectorList } from "@/pages/connectors"
import { Settings } from "@/pages/settings"
import { LoginPage } from "@/pages/login"

const App = () => (
  <Admin
    title="OSS-DLP"
    dataProvider={dataProvider}
    authProvider={authProvider}
    dashboard={Dashboard}
    loginPage={LoginPage}
    requireAuth
    disableTelemetry
  >
    <Resource name="findings" list={FindingList} icon={ShieldAlert} options={{ label: "Findings" }} />
    <Resource name="audit" list={AuditList} icon={FileClock} options={{ label: "Audit log" }} />
    <Resource name="vault" list={VaultList} icon={Archive} options={{ label: "Vault" }} />
    <Resource name="access" list={AccessList} icon={KeyRound} options={{ label: "Access log" }} />
    <Resource name="connectors" list={ConnectorList} icon={Plug} options={{ label: "Connectors" }} />
    <CustomRoutes>
      <Route path="/settings" element={<Settings />} />
    </CustomRoutes>
  </Admin>
)

export default App
