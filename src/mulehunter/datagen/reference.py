"""Reference data for the synthetic Indian banking consortium.

All banks, IFSC prefixes, VPA handles and people are FICTIONAL. Mule "hotspot"
districts are taken from public reporting on Indian cyber-fraud clusters and
are used only as cash-out locations in the simulation.
"""

# bank_code, bank_name, bank_type, ifsc_prefix, vpa_handle, hq_state, bank_num, share_of_customers
BANKS = [
    ("BSB", "Bharat Sahakari Bank", "PUBLIC_SECTOR", "BSBX", "bsb", "Maharashtra", "1101", 0.30),
    ("GNB", "Ganga National Bank", "PUBLIC_SECTOR", "GNBX", "gnb", "Uttar Pradesh", "1202", 0.25),
    ("NVP", "NovaPay Bank", "PRIVATE", "NVPX", "novapay", "Karnataka", "2303", 0.22),
    ("DKB", "Deccan Kisan Bank", "REGIONAL_RURAL", "DKBX", "dkb", "Telangana", "3404", 0.13),
    ("SAM", "Samriddhi Small Finance Bank", "SMALL_FINANCE", "SAMX", "samriddhi", "Rajasthan", "4505", 0.10),
]

# city, state, lat, lon, pincode_prefix, weight (customer distribution), is_mule_hotspot
CITIES = [
    ("Mumbai", "Maharashtra", 19.076, 72.877, "400", 0.10, False),
    ("Pune", "Maharashtra", 18.520, 73.856, "411", 0.06, False),
    ("Delhi", "Delhi", 28.613, 77.209, "110", 0.09, False),
    ("Bengaluru", "Karnataka", 12.971, 77.594, "560", 0.09, False),
    ("Hyderabad", "Telangana", 17.385, 78.486, "500", 0.07, False),
    ("Chennai", "Tamil Nadu", 13.082, 80.270, "600", 0.06, False),
    ("Kolkata", "West Bengal", 22.572, 88.363, "700", 0.06, False),
    ("Ahmedabad", "Gujarat", 23.022, 72.571, "380", 0.05, False),
    ("Jaipur", "Rajasthan", 26.912, 75.787, "302", 0.05, False),
    ("Lucknow", "Uttar Pradesh", 26.846, 80.946, "226", 0.05, False),
    ("Patna", "Bihar", 25.594, 85.137, "800", 0.04, False),
    ("Indore", "Madhya Pradesh", 22.719, 75.857, "452", 0.04, False),
    ("Kochi", "Kerala", 9.931, 76.267, "682", 0.03, False),
    ("Bhubaneswar", "Odisha", 20.296, 85.824, "751", 0.03, False),
    ("Guwahati", "Assam", 26.144, 91.736, "781", 0.02, False),
    ("Warangal", "Telangana", 17.968, 79.594, "506", 0.03, False),
    ("Nashik", "Maharashtra", 19.997, 73.789, "422", 0.03, False),
    ("Jamtara", "Jharkhand", 23.962, 86.802, "815", 0.004, True),
    ("Deoghar", "Jharkhand", 24.482, 86.695, "814", 0.004, True),
    ("Nuh", "Haryana", 28.105, 77.001, "122", 0.004, True),
    ("Bharatpur", "Rajasthan", 27.217, 77.490, "321", 0.004, True),
    ("Mathura", "Uttar Pradesh", 27.492, 77.673, "281", 0.004, True),
]

FIRST_NAMES_M = [
    "Aarav", "Vihaan", "Arjun", "Rohan", "Rahul", "Amit", "Suresh", "Ramesh", "Vikram", "Sanjay",
    "Manoj", "Rajesh", "Kiran", "Naveen", "Prakash", "Deepak", "Anil", "Sunil", "Ravi", "Ajay",
    "Imran", "Faisal", "Harpreet", "Gurpreet", "Venkat", "Srinivas", "Murugan", "Arun", "Abhishek", "Nikhil",
]
FIRST_NAMES_F = [
    "Ananya", "Diya", "Priya", "Pooja", "Sneha", "Kavya", "Lakshmi", "Meena", "Sunita", "Anjali",
    "Neha", "Divya", "Swati", "Rekha", "Geeta", "Asha", "Fatima", "Ayesha", "Simran", "Harleen",
    "Shalini", "Revathi", "Deepa", "Nandini", "Bhavana", "Ishita", "Ritu", "Sakshi", "Tanvi", "Usha",
]
SURNAMES = [
    "Sharma", "Verma", "Gupta", "Patel", "Shah", "Reddy", "Rao", "Naidu", "Iyer", "Nair",
    "Menon", "Pillai", "Das", "Ghosh", "Banerjee", "Mukherjee", "Singh", "Kaur", "Yadav", "Kumar",
    "Jain", "Agarwal", "Mishra", "Pandey", "Tiwari", "Khan", "Sheikh", "Desai", "Kulkarni", "Joshi",
    "Chauhan", "Rathore", "Meena", "Mahato", "Hembram", "Saini", "Bhat", "Hegde", "Gowda", "Patil",
]

# Persona definitions. income = (median annual income INR, lognormal sigma)
PERSONAS = {
    "SALARIED": dict(
        weight=0.32, age=(23, 58), income=(650_000, 0.6),
        occupations=["Software Engineer", "Teacher", "Accountant", "Sales Executive", "Nurse",
                     "Government Employee", "Bank Clerk", "Mechanical Engineer"],
        kyc={"FULL_KYC": 0.75, "VCIP": 0.20, "EKYC_OTP": 0.05},
        onboarding={"BRANCH": 0.45, "DIGITAL": 0.55},
        account_type={"SAVINGS": 0.4, "SALARY": 0.6}),
    "STUDENT": dict(
        weight=0.10, age=(18, 24), income=(60_000, 0.5),
        occupations=["Student"],
        kyc={"FULL_KYC": 0.40, "EKYC_OTP": 0.40, "MIN_KYC": 0.20},
        onboarding={"BRANCH": 0.30, "DIGITAL": 0.70},
        account_type={"SAVINGS": 0.7, "BSBDA": 0.3}),
    "MERCHANT": dict(
        weight=0.07, age=(25, 65), income=(1_500_000, 0.7),
        occupations=["Kirana Store Owner", "Pharmacy Owner", "Garment Trader", "Restaurant Owner",
                     "Electronics Retailer"],
        kyc={"FULL_KYC": 1.0},
        onboarding={"BRANCH": 0.8, "DIGITAL": 0.2},
        account_type={"CURRENT": 1.0}),
    "PENSIONER": dict(
        weight=0.08, age=(60, 82), income=(360_000, 0.4),
        occupations=["Retired"],
        kyc={"FULL_KYC": 1.0},
        onboarding={"BRANCH": 0.9, "DIGITAL": 0.1},
        account_type={"SAVINGS": 1.0}),
    "HOMEMAKER": dict(
        weight=0.10, age=(25, 60), income=(120_000, 0.6),
        occupations=["Homemaker"],
        kyc={"FULL_KYC": 0.7, "EKYC_OTP": 0.3},
        onboarding={"BRANCH": 0.6, "DIGITAL": 0.4},
        account_type={"SAVINGS": 0.7, "BSBDA": 0.3}),
    "GIG_WORKER": dict(
        weight=0.11, age=(20, 40), income=(300_000, 0.4),
        occupations=["Delivery Partner", "Cab Driver", "Freelancer"],
        kyc={"FULL_KYC": 0.5, "EKYC_OTP": 0.4, "MIN_KYC": 0.1},
        onboarding={"BRANCH": 0.2, "DIGITAL": 0.8},
        account_type={"SAVINGS": 1.0}),
    "FARMER": dict(
        weight=0.12, age=(25, 70), income=(200_000, 0.6),
        occupations=["Farmer", "Agricultural Labourer"],
        kyc={"FULL_KYC": 0.8, "EKYC_OTP": 0.2},
        onboarding={"BRANCH": 0.5, "BC_AGENT": 0.5},
        account_type={"SAVINGS": 0.5, "BSBDA": 0.5}),
    "SELF_EMPLOYED": dict(
        weight=0.10, age=(25, 60), income=(800_000, 0.7),
        occupations=["Consultant", "Electrician", "Tailor", "Tutor", "Contractor"],
        kyc={"FULL_KYC": 0.8, "VCIP": 0.2},
        onboarding={"BRANCH": 0.5, "DIGITAL": 0.5},
        account_type={"SAVINGS": 0.6, "CURRENT": 0.4}),
}

# Monthly behaviour of each persona.
# (persona, txn_type, per_month, direction, counterparty_kind, amount_median, amount_sigma,
#  scale_with_income, rounding)
# direction: OUT = account pays, IN = account receives.
EVENT_SPECS = [
    ("SALARIED", "P2M", 8, "OUT", "INT_MERCHANT", 600, 0.9, True, 0),
    ("SALARIED", "P2M", 16, "OUT", "EXT_MERCHANT", 450, 0.9, True, 0),
    ("SALARIED", "BILL_PAY", 4, "OUT", "EXT_BILLER", 1500, 0.7, True, 0),
    ("SALARIED", "P2P", 3, "OUT", "FRIEND", 2000, 0.8, True, 100),
    ("SALARIED", "ATM_WDL", 2, "OUT", "ATM", 3000, 0.5, False, 500),
    ("SALARIED", "SIP_INVEST", 1, "OUT", "EXT_INVEST", 5000, 0.6, True, 500),
    ("STUDENT", "P2P", 1.5, "IN", "PARENT", 5000, 0.5, False, 500),
    ("STUDENT", "P2M", 6, "OUT", "INT_MERCHANT", 250, 0.8, False, 0),
    ("STUDENT", "P2M", 10, "OUT", "EXT_MERCHANT", 200, 0.8, False, 0),
    ("STUDENT", "P2P", 4, "OUT", "FRIEND", 300, 0.7, False, 50),
    ("MERCHANT", "P2M", 60, "IN", "EXT_PERSON", 350, 1.0, False, 0),
    ("MERCHANT", "CASH_DEPOSIT", 4, "IN", "CASH", 40000, 0.6, True, 500),
    ("MERCHANT", "SUPPLIER_PAY", 6, "OUT", "EXT_SUPPLIER", 60000, 0.8, True, 0),
    ("MERCHANT", "BILL_PAY", 3, "OUT", "EXT_BILLER", 5000, 0.6, False, 0),
    ("MERCHANT", "TAX_PAY", 1, "OUT", "EXT_GOVT", 15000, 0.6, True, 0),
    ("MERCHANT", "P2P", 2, "OUT", "FRIEND", 5000, 0.8, False, 500),
    ("PENSIONER", "ATM_WDL", 3, "OUT", "ATM", 4000, 0.5, False, 500),
    ("PENSIONER", "BILL_PAY", 3, "OUT", "EXT_BILLER", 1200, 0.6, False, 0),
    ("PENSIONER", "P2P", 1, "OUT", "FRIEND", 3000, 0.7, False, 500),
    ("PENSIONER", "P2M", 4, "OUT", "INT_MERCHANT", 500, 0.8, False, 0),
    ("HOMEMAKER", "P2P", 2, "IN", "HOUSEHOLD", 8000, 0.5, False, 500),
    ("HOMEMAKER", "P2M", 6, "OUT", "INT_MERCHANT", 400, 0.8, False, 0),
    ("HOMEMAKER", "P2M", 8, "OUT", "EXT_MERCHANT", 350, 0.8, False, 0),
    ("HOMEMAKER", "BILL_PAY", 2, "OUT", "EXT_BILLER", 1000, 0.6, False, 0),
    ("HOMEMAKER", "ATM_WDL", 1, "OUT", "ATM", 2000, 0.5, False, 500),
    ("GIG_WORKER", "PLATFORM_PAYOUT", 20, "IN", "EXT_PLATFORM", 700, 0.6, False, 0),
    ("GIG_WORKER", "P2M", 6, "OUT", "INT_MERCHANT", 250, 0.8, False, 0),
    ("GIG_WORKER", "P2M", 14, "OUT", "EXT_MERCHANT", 200, 0.8, False, 0),
    ("GIG_WORKER", "P2P", 3, "OUT", "FRIEND", 1000, 0.7, False, 100),
    ("GIG_WORKER", "ATM_WDL", 2, "OUT", "ATM", 2000, 0.5, False, 500),
    ("GIG_WORKER", "BILL_PAY", 2, "OUT", "EXT_BILLER", 600, 0.6, False, 0),
    ("FARMER", "GOVT_DBT", 0.25, "IN", "EXT_GOVT", 2000, 0.0, False, 0),
    ("FARMER", "CROP_SALE", 0.5, "IN", "EXT_CLIENT", 40000, 0.7, True, 0),
    ("FARMER", "ATM_WDL", 3, "OUT", "ATM", 3000, 0.5, False, 500),
    ("FARMER", "P2P", 2, "OUT", "FRIEND", 2000, 0.7, False, 100),
    ("FARMER", "P2M", 2, "OUT", "INT_MERCHANT", 400, 0.8, False, 0),
    ("SELF_EMPLOYED", "CLIENT_RECEIPT", 5, "IN", "EXT_CLIENT", 15000, 0.8, True, 0),
    ("SELF_EMPLOYED", "P2M", 8, "OUT", "INT_MERCHANT", 600, 0.8, True, 0),
    ("SELF_EMPLOYED", "P2M", 12, "OUT", "EXT_MERCHANT", 500, 0.8, True, 0),
    ("SELF_EMPLOYED", "P2P", 3, "OUT", "FRIEND", 2000, 0.8, False, 100),
    ("SELF_EMPLOYED", "BILL_PAY", 3, "OUT", "EXT_BILLER", 1500, 0.6, False, 0),
    ("SELF_EMPLOYED", "ATM_WDL", 2, "OUT", "ATM", 3000, 0.5, False, 500),
    ("SELF_EMPLOYED", "SUPPLIER_PAY", 1, "OUT", "EXT_SUPPLIER", 10000, 0.7, True, 0),
]

# Fraud categories as seen on NCRP / 1930 complaints, with victim-payment amount
# distribution (median INR, lognormal sigma) and payments per victim (min, max).
FRAUD_CATEGORIES = {
    "DIGITAL_ARREST": dict(weight=0.18, median=250_000, sigma=0.8, payments=(1, 4)),
    "INVESTMENT_SCAM": dict(weight=0.25, median=80_000, sigma=0.9, payments=(2, 5)),
    "JOB_TASK_SCAM": dict(weight=0.25, median=12_000, sigma=0.8, payments=(2, 6)),
    "UPI_FRAUD": dict(weight=0.15, median=9_000, sigma=0.7, payments=(1, 2)),
    "LOAN_APP_EXTORTION": dict(weight=0.10, median=7_000, sigma=0.6, payments=(1, 4)),
    "SEXTORTION": dict(weight=0.07, median=25_000, sigma=0.7, payments=(1, 3)),
}

# Hour-of-day weights (IST) for genuine customers and for mule handlers.
NORMAL_HOUR_WEIGHTS = [0.3, 0.15, 0.1, 0.1, 0.15, 0.4, 1.2, 2.5, 4, 5.5, 6.5, 6.5,
                       6.5, 6, 6, 6, 6, 6.5, 7, 7.5, 7, 5.5, 3.5, 1.5]
MULE_HOUR_WEIGHTS = [2.5, 2.5, 2.2, 2, 2, 2, 2.5, 3, 4, 5, 5.5, 5.5,
                     5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5, 4.5, 4, 3]

DEVICE_MODELS_ANDROID = ["Redmi Note 12", "Samsung Galaxy M14", "Vivo Y27", "Oppo A78", "Realme 11",
                         "OnePlus Nord CE3", "Samsung Galaxy A34", "Poco X5", "Moto G84"]
DEVICE_MODELS_IOS = ["iPhone 12", "iPhone 13", "iPhone 14", "iPhone 15"]
