/** Plain-language explanations of each mule pattern, shown next to model evidence. */
export const TYPOLOGY_EXPLAIN: Record<string, { label: string; plain: string }> = {
  PASS_THROUGH: {
    label: "Rapid pass-through",
    plain: "Money arrives and leaves almost immediately, so the account acts as a pipe rather than a place to keep money.",
  },
  FAN_IN: {
    label: "Collecting from many victims",
    plain: "Many unrelated people send money to this one account, typical of a 'collector' in the first layer of a scam.",
  },
  CASH_OUT: {
    label: "Cash-out",
    plain: "Funds are withdrawn as cash at ATMs or moved to crypto and wallets, where they become hard to recover.",
  },
  VELOCITY: {
    label: "Sudden spike in activity",
    plain: "Far more transactions or money than usual in a short period.",
  },
  DORMANCY: {
    label: "Dormant account woken up",
    plain: "An account that was quiet for months suddenly becomes active, often after being sold or rented out.",
  },
  KYC_PROFILE: {
    label: "Profile doesn't fit the activity",
    plain: "Light KYC, a new account, or money flows far beyond what the customer's declared income or occupation explains.",
  },
  DEVICE_SHARING: {
    label: "Shared or controlled phone",
    plain: "The same phone, SIM or VPN is used to operate many accounts, a sign that one handler controls them.",
  },
  NETWORK: {
    label: "Connected to known mules",
    plain: "The account sends or receives money from accounts already confirmed as mules.",
  },
  STRUCTURING: {
    label: "Staying under limits",
    plain: "Round amounts or amounts just below reporting thresholds, chosen to avoid scrutiny.",
  },
};

export const GROUP_LABEL: Record<string, string> = {
  txn_behaviour: "Transactions",
  profile_kyc: "Customer profile & KYC",
  device_digital: "Devices & digital access",
  graph_network: "Network links",
};
