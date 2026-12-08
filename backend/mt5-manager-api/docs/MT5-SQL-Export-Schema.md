# MT5 SQL Export Schema Reference
> Source: https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export
> The MetaTrader 5 trading platform exports data in real-time to MySQL, Microsoft SQL Server, FireBird, Oracle, MariaDB and PostgreSQL databases.

## Table of Contents

- [mt5_accounts](#mt5-accounts)
- [mt5_allocations](#mt5-allocations)
- [mt5_allocations_agreements](#mt5-allocations-agreements)
- [mt5_antiddos_servers](#mt5-antiddos-servers)
- [mt5_antiddos_sources](#mt5-antiddos-sources)
- [mt5_automation_actions](#mt5-automation-actions)
- [mt5_automation_conditions](#mt5-automation-conditions)
- [mt5_automation_params](#mt5-automation-params)
- [mt5_automations](#mt5-automations)
- [mt5_clients](#mt5-clients)
- [mt5_commissions](#mt5-commissions)
- [mt5_commissions_tiers](#mt5-commissions-tiers)
- [mt5_corporate](#mt5-corporate)
- [mt5_corporate_links](#mt5-corporate-links)
- [mt5_daily](#mt5-daily)
- [mt5_daily_orders](#mt5-daily-orders)
- [mt5_daily_positions](#mt5-daily-positions)
- [mt5_deals](#mt5-deals)
- [mt5_documents](#mt5-documents)
- [mt5_email](#mt5-email)
- [mt5_feeder_params](#mt5-feeder-params)
- [mt5_feeder_symbols](#mt5-feeder-symbols)
- [mt5_feeder_translates](#mt5-feeder-translates)
- [mt5_feeders](#mt5-feeders)
- [mt5_firewall](#mt5-firewall)
- [mt5_gateway_params](#mt5-gateway-params)
- [mt5_gateway_symbols](#mt5-gateway-symbols)
- [mt5_gateway_translates](#mt5-gateway-translates)
- [mt5_gateways](#mt5-gateways)
- [mt5_groups](#mt5-groups)
- [mt5_groups_symbols](#mt5-groups-symbols)
- [mt5_history_sync](#mt5-history-sync)
- [mt5_history_sync_symbols](#mt5-history-sync-symbols)
- [mt5_holidays](#mt5-holidays)
- [mt5_leverage_rules](#mt5-leverage-rules)
- [mt5_leverage_tiers](#mt5-leverage-tiers)
- [mt5_leverages](#mt5-leverages)
- [mt5_managers](#mt5-managers)
- [mt5_messengers](#mt5-messengers)
- [mt5_messenger_countries](#mt5-messenger-countries)
- [mt5_messenger_groups](#mt5-messenger-groups)
- [mt5_network](#mt5-network)
- [mt5_network_access_servers](#mt5-network-access-servers)
- [mt5_network_antiddos](#mt5-network-antiddos)
- [mt5_network_backup_folders](#mt5-network-backup-folders)
- [mt5_network_backup_servers](#mt5-network-backup-servers)
- [mt5_network_history_servers](#mt5-network-history-servers)
- [mt5_network_trade_servers](#mt5-network-trade-servers)
- [mt5_orders](#mt5-orders)
- [mt5_orders_history](#mt5-orders-history)
- [mt5_pay_rules](#mt5-pay-rules)
- [mt5_pay_rule_conditions](#mt5-pay-rule-conditions)
- [mt5_pay_wallets](#mt5-pay-wallets)
- [mt5_pay_wallet_commissions](#mt5-pay-wallet-commissions)
- [mt5_pay_wallet_countries](#mt5-pay-wallet-countries)
- [mt5_pay_wallet_groups](#mt5-pay-wallet-groups)
- [mt5_pay_wallet_params](#mt5-pay-wallet-params)
- [mt5_payments](#mt5-payments)
- [mt5_payments_history](#mt5-payments-history)
- [mt5_plugin_params](#mt5-plugin-params)
- [mt5_plugins](#mt5-plugins)
- [mt5_positions](#mt5-positions)
- [mt5_prices](#mt5-prices)
- [mt5_report_params](#mt5-report-params)
- [mt5_reports](#mt5-reports)
- [mt5_routing](#mt5-routing)
- [mt5_routing_conds](#mt5-routing-conds)
- [mt5_routing_dealers](#mt5-routing-dealers)
- [mt5_spread_legs](#mt5-spread-legs)
- [mt5_spreads](#mt5-spreads)
- [mt5_streamings](#mt5-streamings)
- [mt5_streaming_groups](#mt5-streaming-groups)
- [mt5_streaming_symbols](#mt5-streaming-symbols)
- [mt5_streaming_topics](#mt5-streaming-topics)
- [mt5_streaming_topic_data](#mt5-streaming-topic-data)
- [mt5_subscriptions](#mt5-subscriptions)
- [mt5_subscription_countries](#mt5-subscription-countries)
- [mt5_subscription_groups](#mt5-subscription-groups)
- [mt5_subscription_news](#mt5-subscription-news)
- [mt5_subscription_symbols](#mt5-subscription-symbols)
- [mt5_symbols](#mt5-symbols)
- [mt5_symbols_sessions](#mt5-symbols-sessions)
- [mt5_time](#mt5-time)
- [mt5_time_weekdays](#mt5-time-weekdays)
- [mt5_users](#mt5-users)

---

## mt5_accounts

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_accounts

Data on the state of trading accounts is exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Primary key. The login of the client, to whom the trading account belongs. |
| CurrencyDigits | Integer | The number of digits after the decimal point in the account deposit currency. |
| Balance | Float | The balance of a trade account. |
| Credit | Float | The current amount of credit given to an account. |
| Margin | Float | The current margin of the account. |
| MarginFree | Float | The free margin of an account. |
| MarginLevel | Float | The margin level as a percentage. It is calculated as a percentage of the current account equity (Equity) to the margin volume (Margin); |
| MarginLeverage | Integer | Margin leverage. |
| MarginInitial | Float | The current size of the initial margin of positions on a trading account. |
| MarginMaintenance | Float | The current size of the maintenance margin of positions on a trading account. |
| Profit | Float | The size of the current profit for all open positions. |
| Storage | Float | The current size of swaps charged for open positions on the account. |
| Floating | Float | The size of floating profit/loss of open positions on the account. The floating profit/loss is calculated as the sum of Profit, Storage and Commission of open positions on the account. |
| Equity | Float | The account equity calculated as a sum of Balance, Credit and Floating. |
| BlockedCommission | Float | The amount of the standard commission locked on the account, which has been accumulated during the day/month. |
| BlockedProfit | Float | The amount of intraday profit locked on the account. |
| Assets | Float | The current total amount of assets on a trading account. |
| Liabilities | Float | The current total amount of liabilities on a trading account. |

---

## mt5_allocations

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_allocations

Account allocation settingsare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Allocation_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| Group | String | The group in which the accounts requested through terminals will be opened. |
| Description | String | Group description displayed in the "Account type" field in client terminals. |
| Company | String | The name of the company whose terminals will have access to this group. |
| Currency | String | Deposit currency in the specified group. |
| CurrencyDigits | Integer | Deposit currency accuracy. |
| AccountType | Integer | Group'sRisk managementtype:0 for Retail Forex, CFD, Futures1 for Stock Exchange, based on margin discount rates2 for Retail Forex, CFD, Futures with hedging |
| DefaultLeveleage | Integer | Default leverage in the specified group. |
| DefaultDeposit | Integer | Default initial deposit in the specified group. |
| Flags | Integer | Additional account allocation settings. Transfered via theEnFlagsenumeration. |
| Leverages | String | The list of available leverage options which can be selected when opening an account in this group. |
| Countries | String | A list of countries where account opening will be available for the specified group. |
| ConfirmationEmail | String | The mail server that will be used to verify email addresses when opening accounts in the specified group. |

---

## mt5_allocations_agreements

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_allocations_agreements

Thelist of agreementsused in the account allocation settings is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Agreement_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Allocation_ID | Integer | The identifier of theaccount allocation configuration, to which the agreement belongs. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| Type | Integer | Agreement type. Transfered using theEnCaptionTypeenumeration. |
| CaptionCustom | String | Title of the user agreement. |
| URL | String | The link where the agreement can be accessed. |
| Flags | Integer | Additional account allocation settings. Transfered via theEnFlagsenumeration. |

---

## mt5_antiddos_servers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_antiddos_servers

The list of trading servers that are accessed through theAnti DDoS Proxy Serveris exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Server_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Login | Integer | The identifier of the Anti DDoS server to which the trading server belongs. |
| Server | Integer | The identifier of the trading server that is accessed this Anti DDoS server. |

---

## mt5_antiddos_sources

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_antiddos_sources

The list of IP addresses belonging to theAnti DDoS provider's proxy servers. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Source_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Login | Integer | The identifier of the Anti DDoS server to which the list belongs. |
| From | String | Start of IP address range. |
| To | String | End of IP address range. |

---

## mt5_automation_actions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_automation_actions

Actions for automation tasksare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Action_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Automation_ID | Integer | Identifier of theautomation taskto which the action belongs. |
| Action | Integer | The action performed when the automation task is triggered. Passed using theEnActionsenumeration. |

---

## mt5_automation_conditions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_automation_conditions

Conditions for automation tasksare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Condition_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Automation_ID | Integer | Identifier of theautomation taskto which the condition belongs. |
| Condition | Integer | Automation task triggering condition. Passed using theEnConditionsenumeration. |
| Rule | Integer | A method for comparing a condition with the specified value. Passed using theEnConditionRuleenumeration. |
| ValueString | String | Condition value of type string. |
| ValueInt | Integer | Condition value of type INT. |
| ValueUInt | Integer | Condition value of type UINT. |
| ValueFloat | Float | Condition value of type double. |
| OrId | Integer | Identifier for the "OR" condition group. If several conditions of the same type have the same OrId, it means that they belong to the same "OR" condition block. |

---

## mt5_automation_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_automation_params

Action parametersfor automation tasks are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Param_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Action_ID | Integer | Identifier of theautomation actionto which the parameter belongs. |
| Param | Integer | Parameter type for the automation action. Passed using theEnParamsenumeration. |
| ParamInt | Integer | Parameter value of type INT. |
| ParamUInt | Integer | Parameter value of type UINT. |
| ParamFloat | Float | Parameter value of type double. |

---

## mt5_automations

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_automations

Automation tasksare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| ParentID | Integer | The ID of the subdirectory in which the automation task is located. |
| Flags | Integer | Additional automation task settings. Passed using theEnFlagsenumeration. |
| Trigger | Integer | A trigger is an event in the platform that, when triggered, should lead to the execution an automation task. Passed using theEnTriggersenumeration. |
| TimeStart | Integer | The date and time from which the task trigger will be checked. Specified in seconds elapsed since 01/01/1970. |
| TimeExpire | Integer | The date and time until which the task trigger will be checked. Specified in seconds elapsed since 01/01/1970. |
| TimeWeekdays | Integer | The days of the week on which the task trigger is allowed to activate. Passed using theEnTriggerWeekdaysenumeration. |
| TimeMonths | Integer | The months in which the task trigger is allowed to activate. Passed using theEnTriggerMonthsenumeration. |
| TimeMonthdays | Integer | The days of the month on which the task trigger is allowed to activate. Passed using theEnTriggerMonthDaysenumeration. |
| EventPauseMinutes | Integer | The number of minutes in the period of time for which the number of repetitions should be checked. |
| EventPauseHours | Integer | The number of hours in the period of time for which the number of repetitions should be checked. |
| EventPauseDays | Integer | The number of days in the period of time for which the number of repetitions should be checked. |
| EventRepeats | Integer | The maximum number of event repetitions. |

---

## mt5_clients

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_clients

Data aboutclientsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ClientID | Integer | Primary key. Unique entry ID. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has changed. |
| ClientType | Integer | Client type:0 — Not specified1 — Individual2 — Corporate3 — Fund |
| ClientStatus | Integer | Client status:0 — Not registered1 — Registered2 — not interested3 — Not completed4 — Completed5 — Information6 — Rejected7 — Approved8 — Financed9 — Active10 — Inactive11 — Suspended12 — Closed13 — Deleted |
| AssignedManager | Integer | The login of the assigned manager. |
| DateCreated | Integer | Client creation date. |
| DateModified | Integer | Client's last modification date. |
| Comment | String | A comment to the client. |
| ComplianceApprovedBy | Integer | The login of the manager by whom the client was approved. |
| ComplianceClientCategory | String | Client compliance category. Currently not used. |
| ComplianceDateApproval | DateTime | The date when the client was approved, in the format of YYYY-MM-DD HH:MM:SS |
| ComplianceDateTermination | DateTime | The date when the provision of services to the client was discontinued, in the format of YYYY-MM-DD HH:MM:SS |
| LeadCampaign | String | The website from which the client came (lead source). |
| LeadSource | String | The name of the marketing campaign, as a result of which the client came (lead campaign). |
| Introducer | String | The login of the user by whom the client was introduced. |
| PersonTitle | String | Client's title. |
| PersonName | String | First name and last name |
| PersonMiddleName | String | Middle name. |
| PersonBirthDate | DateTime | Date of birth, in the format of YYYY-MM-DD HH:MM:SS |
| PersonCitizenship | String | Citizenship. |
| PersonGender | Integer | Gender:0 — Not specified1 — male2 — Female |
| PersonTaxID | String | Client's Tax ID. |
| PersonDocumentType | String | Document type of document: passport, driver's license, etc. |
| PersonDocumentNumber | String | Document number. |
| PersonDocumentDate | DateTime | Document issue date, in the format of YYYY-MM-DD HH:MM:SS |
| PersonDocumentExtra | String | Additional document information. |
| PersonEmployment | Integer | Employment status:0 — Unemployed1 — Employed2 — Entrepreneur or self-employed3 — Retired4 — Student5 — Other |
| PersonIndustry | Integer | Employment area:0 — Not specified1 — Agriculture, Food and Natural Resources2 — Architecture and Construction3 — Business Administration and Management4 — Art, Audio/Video Technology and Communication5 — Education and Training6 — State and Administrative Management7 — Health8 — Tourism and Hospitality9 — Information Technology10 — Legal and Public Safety, Correction and Protection Services11 — Manufacturing12 — Marketing and Sales13 — Science and Technology14 — Engineering and Mathematics15 — Transportation, Distribution and Logistics16 — other |
| PersonEducation | Integer | Education:0 — Not specified1 — Secondary2 — Bachelor's degree or equivalent3 — Master's degree or equivalent4 — PhD or equivalent5 — other |
| PersonWealthSource | Integer | Source of income:0 — Employment/business activity1 — Savings or investments2 — Gift or inheritance3 — other |
| PersonAnnualIncome | Float | Annual income. |
| PersonNetWorth | Float | Net assets. |
| PersonAnnualDeposit | Float | Annual deposit. |
| CompanyName | String | Company name. |
| CompanyRegNumber | String | Company registration number. |
| CompanyRegDate | String | company registration date. |
| CompanyRegAuthority | String | Company registration authority. |
| CompanyVat | String | VAT number. |
| CompanyLei | String | LEI number for EMIR reports. |
| CompanyLicenseNumber | String | Company license number. |
| CompanyLicenseAuthority | String | Licensing authority. |
| CompanyCountry | String | Country of incorporation. |
| CompanyAddress | String | Company's legal address. |
| CompanyWebsite | String | Company's webiste. |
| ContactPreferred | Integer | Preferred method of communication:0 — Not specified1 — Email2 — Telephone3 — SMS4 — Messenger |
| ContactLanguage | String | Client's language. |
| ContactEmail | String | Client's email. |
| ContactPhone | String | Phone number. |
| ContactMessengers | String | Messengers. |
| ContactSocialNetworks | String | Accounts in social networks. |
| ContactLastDate | DateTime | Last contact date, in the format of YYYY-MM-DD HH:MM:SS |
| AddressCountry | String | Client's country. |
| AddressPostcode | String | Client's postal code. |
| AddressStreet | String | Client's address. |
| AddressState | String | State/region of residence. |
| AddressCity | String | City. |
| ExperienceFX | Integer | Forex trading experience, number of years. |
| ExperienceCFD | Integer | CFD trading experience, number of years. |
| ExperienceFutures | Integer | Futures trading experience, number of years. |
| ExperienceStocks | Integer | Stock trading experience, number of years. |
| ClientOrigin | Integer | How the client record was created:0 — manually1 — based on a demo account2 — based on a contest account3 — based on a preliminary account4 — based on a real account |
| ClientOriginLogin | Integer | The number of the account, based on which the client record was created. |

---

## mt5_commissions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_commissions

Commission settings for groupsare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Commission_ID | Integer | Primary key. A uniquecommission setting ID. |
| Group_ID | Integer | ID of the group, a commission setting belongs to. |
| Description | String | Commission setting description (up to 64 characters). |
| Path | String | Path to a symbol or a group of symbols covered by a commission setting. |
| Mode | Integer | Commission type: 0 — standard, 1 — agent. |
| ModeRange | Integer | Commissionlevels type:0 — volume1 — turnover in money2 — turnover in volume |
| ModeCharge | Integer | Commissioncharge mode:0 — daily1 — monthly2 — instant |
| TurnoverCurrency | String | Currency, in which themoney turnoveris calculated. |
| ModeEntry | Integer | Commission calculation mode depending on the trade direction:0 — all trades regardless of direction.1 — only entry deals.2 — only exit deals. |
| ModeAction | Integer | Commission calculation mode depending on the trade type:0 — all trades regardless of type.1 — only Buy deals.2 — only Sell deals. |
| ModeProfit | Integer | Commission calculation modes depending on the deal profit:0 — all deals.1 — only profitable deals.2 — only losing deals. |
| ModeReason | Integer | Commission calculation modes depending on the reason for the deal.0x00000000 — no commission will be charged for any trades.0x00000001 — the deal was performed by the client manually via the client terminal.0x00000002 — the deal was performed by the client using an Expert Advisor.0x00000004 — the deal was performed by a dealer via the Manager terminal.0x00000008 — the deal was performed from an external trading system.0x00000010 — the deal was performed via the MetaTrader 5 mobile terminal for Android or iPhone.0x00000020 — the deal was performed via the web terminal.0x00000040 — the deal was performed as a result of copying of a trading signal, in accordance with the subscription, in the client terminal. |

---

## mt5_commissions_tiers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_commissions_tiers

Commission levelsare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Tier_ID | Integer | Primary key. Uniquecommission level ID. |
| Commission_ID | Integer | ID of the commission settingthe level belongs to. |
| Mode | Integer | Commission calculation unit:0 — account currency1 — base currency2 — profit currency3 — margin currency4 — points5 — percentage6 — specified currency |
| Type | Integer | Commission charge type:0 — per trade1 — per volume |
| Value | Float | Commission sum. Commission units depend on the commission calculation method (Mode). |
| RangeFrom | Float | The minimum deal volume (turnover), from which the commission will be charged. |
| RangeTo | Float | The maximum trade volume (turnover), from which the commission will be charged. |
| Minimal | Float | The minimum amount of commission. The value is specified in the group deposit currency. |
| Currency | String | Commission calculation currency (if "Specified currency" is selected in the Mode field). |

---

## mt5_corporate

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_corporate

Corporate linksettings are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Corporate_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| Group | String | The group of accounts for which the links will be displayed. |
| Description | String | The description to be displayed in the list of settings. |
| Company | String | Company name (White Label) in whose terminals the links will be displayed. |
| Flags | Integer | Additional settings. The field is currently not in use. |
| Countries | Integer | The list of countries for which the links will be displayed. |

---

## mt5_corporate_links

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_corporate_links

The list of links fromcorporate linksettings is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Link_ID | Integer | Primary key. A unique link identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Corporate_ID | Integer | Identifier of theconfigurationto which the link belongs. |
| CaptionType | Integer | Link type. Passed using theEnCaptionTypeenumeration. |
| CaptionCustom | String | Custom link name. |
| Url | String | Link address. |
| Flags | Integer | Additional settings. The field is currently not in use. |

---

## mt5_daily

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_daily

Daily reports generated for clients are exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Datetime | DateTime | The date and time of the daily report generation. |
| Login | Integer | The login of the client for whom the daily report is generated. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| DatetimePrev | DateTime | Date and time of the previous daily report generation in the YYYY-MM-DD HH:MM:SS. |
| Group | String | The group of a client in a daily report. |
| Currency | String | The client's deposit currency in a daily report. |
| Company | String | The company serving the client in a daily report. |
| EMail | String | An email of a client in a daily report. |
| Balance | Float | The size of a client's balance in a daily report. |
| Credit | Float | The amount of a client's credit funds in a daily report. |
| InterestRate | Float | The amount of accumulated annual interest. Annual interest is calculated every day in accordance with thegroup settingsand is accumulated in a separate account field. At the end of each month, the accumulated amount is credited to the account balance using anInterest rateoperation, and the InterestRate value is reset to zero. |
| CommissionDaily | Float | The amount of a client's commissions for a day in a report. |
| CommissionMonthly | Float | The total amount of a client's commissions for the current month in a report. |
| AgentDaily | Float | The amount of agent commission charged for a client's trade operations for a reported day. |
| AgentMonthly | Float | The amount of agent commission charged for a client's trade operations for the current month. |
| BalancePrevDay | Float | The value of a client's balance as of the end of the previous day. |
| BalancePrevMonth | Float | The value of a client's balance as of the end of the current month. |
| EquityPrevDay | Float | The value of a client's equity as of the end of the previous day. |
| EquityPrevMonth | Float | The value of a client's equity as of the end of the previous trading month. |
| Margin | Float | The size of a client's margin in a daily report. |
| MarginFree | Float | A client's free margin in a daily report. |
| MarginLevel | Float | The margin level of a client in a daily report. |
| MarginLeverage | Integer | The margin leverage of a client in a daily report. |
| Profit | Float | The size of the current profit for all open positions of a client in a daily report. |
| ProfitStorage | Float | The current size of swaps charged for a client's open positions for a day, but not yet reflected in the balance. |
| ProfitEquity | Float | The amount of the current floating equity of a client in a daily report. |
| ProfitAssets | Float | The current amount of a client's assets in a daily report. It is only used for theExchange risk management model. |
| ProfitLiabilities | Float | The current amount of a client's liabilities in a daily report. It is only used for theExchange risk management model. |
| DailyProfit | Float | The amount of a client's daily profit. |
| DailyBalance | Float | The amount accrued to a client's balance during the reported day. |
| DailyCredit | Float | The amount of credit given to a client during the reported day. |
| DailyCharge | Float | The amount of other charges to the client's balance during the reported day. |
| DailyCorrection | Float | The amount of corrective balance operations for a reported day. |
| DailyBonus | Float | The amount of bonuses added to the client's balance for the reported day. |
| DailyStorage | Float | The amount of swaps calculated for the client for a reported day. |
| DailyCommInstant | Float | The amount of instant commissions charged from the client for a reported day. |
| DailyCommRound | Float | The amount of turnover commissions charged from the client for a reported day. |
| DailyCommFee | Float | Thefeeamount charged for the client's deals for the reported day. |
| DailyDividend | Float | The amount of dividends accrued to the client for a reported day. |
| DailyTaxes | Float | The amount of taxes withheld from the client for the reported day. |
| DailySOCompensation | Float | The amount of negative balance compensation accrued to the client for a reported day. |
| DailyAgent | Float | The amount of agent commission charged for a client's trade operations for a reported day. |
| DailyInterest | Float | The amount accrued to a client as part of the annual interest rate for the reported day. |

---

## mt5_daily_orders

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_daily_orders

Data on the end-of-day status of openordersis exported to this table. The table is generated only if thebackup server settingshave the "Export additional columns for daily reports \ Orders from daily reports" option enabled. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Datetime | DateTime | The date for which the order status was saved. |
| Order | Integer | Primary key. Order ticket. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| ExternalID | String | The order ID in external trading systems. |
| Login | Integer | The login of the client, to whom the order belongs. |
| Dealer | Integer | The login of a dealer, who has processed an order. |
| Symbol | String | The symbol of an order. |
| Digits | Integer | The number of decimal places in the price of an order. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has placed the order. |
| ContractSize | Float | The contract size of the symbol, for which an order was placed. |
| State | Integer | The current state of an order. Passed as a value of theEnOrderModeenumeration. |
| Reason | Integer | The reason for placing the order. Passed as a value of theEnOrderReasonenumeration. |
| TimeSetup | DateTime | Order placement time in the YYYY-MM-DD HH:MM:SS format. |
| TimeSetupMsc | DateTime | Order placement time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| TimeExpiration | DateTime | Order expiration time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDone | DateTime | Order execution time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDoneMsc | DateTime | Order execution time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| ModifyFlags | Integer | The order modification flags. Passed as a value of theEnTradeModifyFlagsenumeration (sum of values of appropriate flags). |
| Type | Integer | Order type. Passed as a value of theEnOrderTypeenumeration. |
| TypeFill | Integer | Order filling type. Passed as a value of theEnOrderFillingenumeration. |
| TypeTime | Integer | Order expiration type. Passed in a value of theEnOrderTimeenumeration. |
| PriceOrder | Float | Order price. |
| PriceTrigger | Float | The order triggering price. |
| PriceCurrent | Float | The current price of the symbol, for which an order has been placed. |
| PriceSL | Float | The Stop Loss level of an order. |
| PriceTP | Float | The Take Profit level of an order. |
| VolumeInitial | Integer | The initial order volume. One unit corresponds to 1/10000 lot. |
| VolumeInitialExt | Integer | The initial order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeCurrent | Integer | The current unfilled volume of an order. One unit corresponds to 1/10000 lot. |
| VolumeCurrentExt | Integer | The current unfilled order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| ExpertID | Integer | The ID of the Expert Advisor that has placed the order. |
| PositionID | Integer | The position ID (ticket) set in the order. |
| PositionByID | Integer | The opposite position ID (ticket) set in the order. The property is set for Close By operations (OP_CLOSE_BY). The ticket of the position that is closed by the opposite one is set in PositionID. |
| Comment | String | A comment to an order. |
| ActivationMode | Integer | Order activation type. Passed in a value of theEnOrderActivationenumeration. |
| ActivationTime | DateTime | Order activation time in the YYYY-MM-DD HH:MM:SS format. |
| ActivationPrice | Float | The price, at which the order was activated. |
| ActivationFlags | Integer | Order activation flags. Passed as a value of theEnTradeActivationFlagsenumeration (sum of values of appropriate flags). |
| RateMargin | Float | The rate of conversion of the margin currency of the symbol to the deposit currency of the user, which is used when calculating the margin requirements for the order. |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_daily_positions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_daily_positions

Data on the end-of-day status of positions is exported to this table. The table is generated only if thebackup server settingshave the "Export additional columns for daily reports \ Orders from daily reports" option enabled. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Datetime | DateTime | The date for which the position status was saved. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Login | Integer | The login of the client, to whom the trade position belongs. |
| Symbol | String | The symbol of a trade position. |
| Action | Integer | Position type. Passed in a value of theEnPositionActionenumeration. |
| Digits | Integer | The number of decimal places in the price of a position. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has opened the position. |
| Reason | Integer | The reason for position opening. Passed in a value of theEnPositionReasonenumeration. |
| ContractSize | Float | The contract size of the symbol, for which a position is opened. |
| Position | Integer | The ticket (unique identifier) of a trade position in a MetaTrader 5 platform. |
| ExternalID | String | The position ticket (unique number) in an external trading system. |
| TimeCreate | DateTime | Time of position creation, in seconds that have elapsed since 01.01.1970. |
| TimeUpdate | DateTime | Time of the last modification of a position, in seconds that have elapsed since 01.01.1970. The modification time of a position is the time of the last modification of its volume. Virtually, it is the time of the last deal performed by the financial instrument that corresponds to that position. |
| TimeCreateMsc | DateTime | Position generation time in the YYYY-MM-DD HH:MM:SS.MS format. |
| TimeUpdateMsc | DateTime | Time of a trading position last change in the YYYY-MM-DD HH:MM:SS.MS format. The modification time of a position is the time of the last modification of its volume. Virtually, it is the time of the last deal performed by the financial instrument that corresponds to that position. |
| PriceOpen | Float | The weighted average open price of a position. Calculated by the following formula: (price of deal 1 * volume of deal 1 1 + ... + price of deal N * volume of deal N) / (volume of deal 1 + ... + volume of deal N). |
| PriceCurrent | Float | The current price of the symbol, for which a trade position has been opened. |
| PriceSL | Float | The Stop Loss level of a trade position. |
| PriceTP | Float | The Take Profit level of a trade position. |
| Volume | Integer | The volume of a trade position. One unit corresponds to 1/10000 lot. |
| VolumeExt | Integer | The trade position volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| Profit | Float | Returns of a trade position in deposit currency. |
| Storage | Float | The swap size for a position in deposit currency. |
| RateProfit | Float | The exchange rate of the profit currency of a position to the deposit currency of a client group. |
| RateMargin | Float | The exchange rate of the margin currency of a position to the client's deposit currency. |
| ExpertID | Integer | The ID of the Expert Advisor that has opened the position. |
| ExpertPositionID | Integer | Position ID. |
| Comment | String | A comment to a position. |
| Dealer | Integer | The login of a dealer, who has processed an order, which opened the position. |
| ActivationMode | Integer | Position activation type. Passed in a value of theEnActivationenumeration. |
| ActivationTime | DateTime | Position activation time in the YYYY-MM-DD HH:MM:SS.MS format. |
| ActivationPrice | Float | Position activation price. |
| ActivationFlags | Integer | Position activation flags. Passed as a value of theEnTradeActivationFlagsenumeration (sum of values of appropriate flags). |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_deals

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_deals

Data ondealsis exported to the table. If"Export history orders and deals into separate tables by years"option is enabled in settings, deals for each year are exported to a separate table. A year is specified in the table heading, for example, mt5_deals_2012. If the option is disabled, all deals are exported to a single mt5_deals table.

| Name | Type | Description |
|------|------|-------------|
| Deal | Integer | Primary key. The ticket of a deal. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Login | Integer | The login of the client, to whom the deal belongs. |
| Dealer | Integer | The login of a dealer, who has processed a deal. |
| Order | Integer | The ticket of the order, as a result of which a deal was executed. |
| Action | Integer | Type of action performed with a deal. Passed in a value of theEnDealActionenumeration. |
| Entry | Integer | Deal direction. Passed in a value of theEnEntryFlagsenumeration. |
| Digits | Integer | The number of decimal places in the price of a deal. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has executed the deal. |
| ContractSize | Float | The contract size of the symbol, for which a deal was executed. |
| Time | DateTime | Trade execution time in the YYYY-MM-DD HH:MM:SS format. |
| Symbol | String | The symbol, for which a deal is executed. |
| Price | Float | The price of the deal. |
| PriceSL | Float | The Stop Loss level of a deal. Stop Loss values for entry and reversal deals are set in accordance with the Stop Loss of orders, which initiated these deals. The Stop Loss values ​​of appropriate positions as of the time of position closing are used for exit deals. |
| PriceTP | Float | Take Profit values for entry and reversal deals are set in accordance with the Take Profit of orders, which initiated these deals. The Take Profit values ​​of appropriate positions as of the time of position closing are used for exit deals. |
| Volume | Integer | The deal volume. One unit corresponds to 1/10000 lot. |
| VolumeExt | Integer | The deal volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeClosed | Integer | The position volume that was closed by the deal. One unit corresponds to 1/10000 lot. |
| VolumeClosedExt | Integer | The extended accuracy volume of a position that was closed by this deal. One unit corresponds to 1/100000000 lot. |
| Profit | Float | Profit from a deal. |
| Value | Float | The deal value in client deposit currency. |
| Storage | Float | The swap size for a deal. |
| Commission | Float | The amount ofcommissioncharged for a deal. |
| Fee | Float | Feeper deal. |
| RateProfit | Float | The exchange rate of the profit currency of a deal to the deposit currency of a client group. |
| RateMargin | Float | The exchange rate of the margin currency of a deal to the client's deposit currency. |
| ExpertID | Integer | The ID of the Expert Advisor that has executed a deal. |
| PositionID | Integer | The position identifier (ticket) for a deal. |
| Comment | String | Comment to a deal. |
| ProfitRaw | Float | The amount of return resulting from a deal. Return is specified in the profit currency of the symbol, for which the deal is executed. |
| PricePosition | Float | The price of the position closed with this deal. |
| TickValue | Float | The tick value price for a deal. |
| TickSize | Float | The tick size for a deal. |
| Flags | Integer | The common flags of a deal. This parameter is reserved for future use. |
| Reason | Integer | The reason for performing a deal. Passed in a value of theEnDealReasonenumeration. |
| Gateway | String | The ID of a gateway, using which a deal was performed. |
| PriceGateway | Float | The price that was actually used for performing a deal through a gateway in an external trading system without taking in consideration its price transformation settings of the gateway. |
| MarketBid | Float | The market Bid price as at the time of deal execution by the server. The field is only filled for the deals which were created after the platform was updated to build 2890 or higher. For earlier deals, the value will be zero. |
| MarketAsk | Float | The market Ask price as at the time of deal execution by the server. The field is only filled for the deals which were created after the platform was updated to build 2890 or higher. For earlier deals, the value will be zero. |
| MarketLast | Float | The market Last price as at the time of deal execution by the server. The field is only filled for the deals which were created after the platform was updated to build 2890 or higher. For earlier deals, the value will be zero. |
| TimeMsc | DateTime | Trade execution time in the YYYY-MM-DD HH:MM:SS.MS format. |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry: [{"pos":0,"app_id":1,"valInt":500,"valUInt":500,"valDbl":0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_documents

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_documents

Data aboutclient documentsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| DocumentID | Integer | Primary key. Unique document ID. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has changed. |
| RelatedClient | Integer | The ID of the client to whom the document belongs. Corresponds to Client ID from themt5_clientstable. |
| ApprovedDate | DateTime | Document approval date, in the format of YYYY-MM-DD HH:MM:SS |
| ApprovedBy | Integer | The login of the manager by whom the document was approved. |
| DateIssue | DateTime | Document issue date, in the format of YYYY-MM-DD HH:MM:SS |
| DateExpiration | DateTime | Document expiration date, in the format of YYYY-MM-DD HH:MM:SS |
| DocumentType | Integer | Document type:0 — Other1 — Proof of identity2 — Proof of address3 — Registration address4 — CEO's ID document5 — Certificate of Registration6 — Certificate of Directors7 — Certificate of good standing |
| DocumentName | String | Document name. |
| DocumentComment | String | Comment to the document. |
| DocumentStatus | Integer | Document status:0 — New1 — Approved2 — Rejected3 — Archived4 — Deleted |

---

## mt5_email

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_email

Mail serversettings are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| SenderMail | String | The email address, from which emails are sent via the mail server configurations. |
| SenderName | String | The sender name in the mail server configuration. |
| Server | String | The SMTP server address in the mail server configuration. |
| Login | String | The SMTP login in the mail server configuration. |
| Flags | Integer | Advanced mail server settings. Transfered via theEnFlagsenumeration. |

---

## mt5_feeder_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_feeder_params

The table stores exported data onadditional data feed settings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ParamID | String | The unique identifier of the parameter. |
| Feeder | String | The name of the data feed, to which the setting applies. |
| Type | Integer | Parameter type:0 — string1 — integer2 — floating-point number3 — time4 — date5 — date and time6 — list of groups7 — list of symbols8 — bool9 — color |
| Value | String | The value of the parameter. |

---

## mt5_feeder_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/mt5_feeder_symbols

Data onsymbol settings for data feedsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol_ID | Integer | Unique entry ID. |
| FeederName | String | The name of the data feed, to which the configuration applies. |
| Symbol | String | The name of the symbol in the trading platform. |

---

## mt5_feeder_translates

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_feeder_translates

Data aboutconversion settings of data feedsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol | String | The name of the symbol in the trading platform. |
| Feeder | String | The name of the data feed, to which the conversion setting applies. |
| Source | String | The name of the symbol on the source server. |
| BidMarkup | Integer | Markup for the symbol's Bid price received from the data feed. |
| AskMarkup | Integer | Markup for the symbol's Ask price received from the data feed. |
| Digits | Integer | The number of digits after the decimal point in the price of the symbol that receives quotes. |

---

## mt5_feeders

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_feeders

Data aboutdata feed settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Module | String | The name of the data feed module. |
| GatewayServer | String | The addresses at which the data feed will accept connections from the history server. |
| FeedServer | String | The addresses of the server to which the data feed is connected. |
| Enable | Integer | The data feed configuration status: 0 — disabled, 1 — enabled. |
| Mode | Integer | Data feed operation mode. Passed using theEnFeedersModeenumeration as a sum of flags. For example, 1 means that the data feed receives news, 9 — receives news while working in the "remote datafeed" mode. |
| Timeout | Integer | Timeout of a data feed before reconnecting. |
| TimeoutReconnect | Integer | Timeout between attempts to reconnect to the source server. |
| TimeoutSleep | Integer | Timeout between the series of reconnections to the source server. |
| AttemptsSleep | Integer | The number of attempts in the series of reconnections to the source server. |
| Symbols | String | The list of symbols for which the data feed provides quotes. |
| SysConnection | Integer | The status of the data feed connection to a source server. 0 — no connection, 1 — connected. |
| SysLastTime | DateTime | The time of the last reconnection to the source server in the YYYY-MM-DD HH:MM:SS.MSC format. |
| Company | String | The name of the company who signed the executable file of the data feed. |
| Issuer | String | The certification authority that issued the certificate of the above company. |
| TickStatsCount | Integer | The amount of price statistics received by the data feed from an external data source during the current session. |
| TicksCount | Integer | The number of price changes received by the data feed from an external data source during the current session. |
| BooksCount | Integer | The number of Market Depth changes received by the data feed from an external data source during the current session. |
| NewsCounts | Integer | The number of news items received by the data feed from an external data source during the current session. |
| BytesReceived | Integer | The volume of traffic (in bytes) received by the data feed during the current session. |
| BytesSent | Integer | The volume of traffic (in bytes) sent by the data feed during the current session. |
| StateFlags | Integer | Flags of states. |

---

## mt5_firewall

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_firewall

Data on thefirewall settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Action | Integer | The type of actions undertaken in accordance with the firewall rule:0 — block1 — allow2 — always allow |
| From | String | Beginning of the range of the IP addresses the firewall rule is applied to. |
| To | String | End of the range of the IP addresses the firewall rule is applied to. |
| Comment | String | A comment to the firewall rule. |
| Rule_Index | Integer | The index number of the configuration in the list, starting from 0. |

---

## mt5_gateway_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_gateway_params

The table stores exported data onadditional report settings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ParamID | String | The unique identifier of the parameter. |
| GatewayName | String | The name of the gateway configuration the setting applies to. |
| Type | Integer | Parameter type:0 — string1 — integer2 — floating-point number3 — time4 — date5 — date and time6 — list of groups7 — list of symbols8 — bool9 — color |
| Value | String | Parameter value. |

---

## mt5_gateway_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/mt5_gateway_symbols

Data onsymbol settings for gatewaysis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol_ID | Integer | Unique entry ID. |
| GatewayName | String | The name of the data feed, to which the configuration applies. |
| Symbol | String | The name of the symbol in the trading platform. |

---

## mt5_gateway_translates

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_gateway_translates

Data aboutprice translation settings in the gatewayis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol | String | The name of the symbol in the trading platform. |
| GatewayName | String | The name of the gateway configuration the setting applies to. |
| Server | Integer | The ID of the trade server, for which the plugin is configured. |
| Source | String | The symbol name in the data feed, to which the gateway connects. |
| BidMarkup | Integer | Correction for the Bid price received for a symbol from the data source, to which the gateway connects. |
| AskMarkup | Integer | Correction for the Ask price received for a symbol from the data source, to which the gateway connects. |
| Digits | Integer | The number of digits after the decimal point in the price of the symbol that receives quotes. |

---

## mt5_gateways

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_gateways

Data on thegateway settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Module | String | Gateway module name. |
| GatewayServer |  | The address at which the gateway accepts connections from the history and trade servers. |
| TradingServer |  | Address of the server to which the gateway connects. |
| Enable | Integer | Gateway operation mode: 0 — disabled, 1 — enabled. |
| Flags | Integer | Gateway operation flags:0x00000001 — gateway works as a remote application.0x00000002 — gateway is allowed to import symbol settings.0x00000004 — do not broadcast quotes from the gateway in the system.0x00000008 — gateway can manage clients' balances using IMTExecution::TE_BALANCE_CHANGE and IMTExecution::TE_BALANCE_CORRECT trade executions.0x00000010 — if enabled, the gateway log receives additional operation data, including the results of measuring the trading operations handling speed. A more detailed information on extended logging is provided in theJournal of Gatewayssection.0x00000020 — gateway supports requesting the state of external trading system positions. The request is made from thePositionstab of the gateway.0x00000040 — collect advanced metrics related to request processing by the gateway.0x00000100 — gateway is running in demo mode. The mode is checked based on the license at the time the module is loaded.0x00000200 — gateway is integrated into the platform. |
| Gateway | String | Gateway module name. |
| TimeoutReconnect | Integer | Timeout between attempts to reconnect to an external server in seconds. |
| TimeoutSleep | Integer | Timeout between the series of reconnections to an external server in seconds. |
| AttempsSleep | Integer | Number of attempts in a series of reconnections to an external server. |
| ID | Integer | The gateway ID. |
| Symbols | Array | The list of symbols for which the gateway provides quotes and processes trading operations. |
| SysConnection | Integer | The state of gateway connection to an external trading system: 0 — connected, 1 — disconnected. |
| SysLastTime | Integer | The time of the last successful gateway connection to an external trading system in the YYYY-MM-DD HH:MM:SS.MS format. |
| Company | String | The company by which the gateway executable is signed. |
| Issuer | String | The certification authority that issued the certificate to the above company. |
| TickStatsCount | Integer | The number of price statistics changes received by the gateway from the external system for the current session. |
| TicksCount | Integer | The number of price changes received by the gateway from the external system for the current session. |
| BooksCount | Integer | The number of Market Depth changes received by the gateway from an external trading system for the current session. |
| TradeAverageTime | Integer | Average time spent by the gateway to process one trading operation in milliseconds. |
| TradeRequestsCount | Integer | The number of trading operations processed by the gateway during the current session. |
| BytesReceived | Integer | Traffic volume received by the gateway during the current session. |
| BytesSent | Integer | Traffic volume sent by the gateway during the current session. |
| StateFlags | Integer | Flags of states. Currently not used. |

---

## mt5_groups

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_groups

Groups'configurations are exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Group_ID | Integer | Primary key. Unique group ID for more efficient request of the group data from the database. Assigned automatically during the export. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Group | String | The name of a group, including a path to it in accordance with the hierarchy. |
| Server | Integer | The ID of the trade server, to which the group is linked. |
| PermissionFlags | Integer | Flags of group permissions. Passed as a value of theEnPermissionsFlagsenumeration (sum of values of appropriate flags). |
| AuthMode | Integer | Authorization mode for accounts in the group. Passed in a value of theEnAuthModeenumeration. |
| AuthPasswordMin | Integer | The minimum password length for accounts in the group. |
| Company | String | Name of the company that services the group. |
| CompanyPage | String | The website address of the company that services the group. |
| CompanyEmail | String | The email address of the company that services the group. |
| CompanySupportPage | String | The technical support website address of the company that services the group. |
| CompanySupportEmail | String | The technical support email address of the company that services the group. |
| CompanyCatalog | String | The name of the subdirectory that stores the templates of reports, emails, etc. for the company that services this group. |
| Currency | String | The group deposit currency. |
| CurrencyDigits | Integer | The number of digits after the decimal point in the group deposit currency. |
| ReportsMode | Integer | Report generation modes. Passed in a value of theEnReportsModeenumeration. |
| ReportsFlags | Integer | Report sending options. Passed as a value of theEnReportFlagsenumeration (sum of values of appropriate flags). |
| ReportsEmail | String | The mail serverused for sending reports to clients from the group. |
| ReportsSMTP | String | Address of SMTP server for sending reports. The field is obsolete and is not updated. |
| ReportsSMTPLogin | String | A login for the authorization on the SMTP server that is used for sending reports. The field is obsolete and is not updated. |
| NewsMode | Integer | The mode of news sending to the clients from the group. Passed in a value of theEnNewsModeenumeration. |
| NewsCategory | String | The categories of news received by the group. Use the backslash character "\" to specify subcategories. |
| NewsLangs | Array of integer numbers | The array of languages, in which the group receives news. The language is specified in the LANGID format used in theMS Windows(value from Prim.lang.identifier). |
| MailMode | Integer | The mode of operation of the internal mail system for the group. Passed in a value of theEnMailModeenumeration. |
| TradeFlags | Integer | Trade options of the group. Passed as a value of theEnTradeFlagsenumeration (sum of values of appropriate flags). |
| TradeInterestrate | Float | The annual interest rate on deposits of the group accounts. |
| TradeVirtualCredit | Float | The amount of additional funds that a brokerage company can provide to a client for opening a position with a volume larger than allowed by the client's current funds. |
| MarginFreeMode | Integer | The mode of using of floating profit/loss in the free margin. Passed in a value of theEnFreeMarginModeenumeration. |
| MarginSOMode | Integer | The mode of checking the levels of Stop Out and Margin Call. Passed in a value of theEnStopOutModeenumeration. |
| MarginCall | Float | The level of Margin Call. Units are determined by the MarginSOMode parameter. |
| MarginStopOut | Float | The level of Stop Out. Units are determined by the MarginSOMode parameter. |
| MarginFreeProfitMode | Integer | The mode of using the profit/loss fixed during a trade day in the free margin. |
| MarginMode | Integer | The risk management model of the group. |
| MarginFlags | Integer | Margin calculation flags. |
| DemoLeverage | Integer | The default credit leverage for demo accounts opened in the group. |
| DemoDeposit | Float | The default amount of deposit for demo accounts opened in the group. |
| LimitHistory | Integer | The maximum number of days, for which the group can request data on conducted trade operation. Passed in a value of theEnHistoryLimitenumeration. |
| LimitOrders | Integer | The maximum number of orders that can be simultaneously placed by an account from this group. |
| LimitSymbols | Integer | The maximum number of symbols, for which an account can simultaneously receive quotes. |
| LimitPositions | Integer | The maximum number of open positions which the client can have on the account at the same time. |
| LimitPositionsVolume | Float | Currently the field is not used. |
| TradeTransferMode | Integer | The mode of transferring funds between accounts. |

---

## mt5_groups_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_groups_symbols

Individualsymbol settings for groupsare exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol_ID | Integer | Primary key. Unique symbol ID for the group. |
| Group_ID | Integer | ID of the group, to which symbol settings are applied. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Path | String | The path to a symbol or group of symbols that are subject to the special group settings. |
| TradeMode | Integer | The symbol trading mode for the group. Passed in a value of theEnTradeModeenumeration. |
| ExecMode | Integer | The symbol execution mode for the group. Passed in a value of theEnExecutionModeenumeration. |
| FillFlags | Integer | Types of filling allowed for the symbol in this group. Passed as a value of theEnFillingFlagsenumeration (sum of values of appropriate flags). |
| ExpirFlags | Integer | Types of order expiration allowed for the symbol in this group. Passed as a value of theEnExpirationFlagsenumeration (sum of values of appropriate flags). |
| SpreadDiff | Integer | Difference between the symbol spread for the group and the default spread. |
| SpreadDiffBalance | Integer | The balance of spread difference set for the group. The balance of spread difference is set a shift from the equal distribution of the spread difference value between Bid and Ask prices. For example, if the spread difference is equal to 4 and it is distributed as -2 Bid/+2 Ask, then the balance of spread difference value is 0. The -3 Bid/+1 Ask ratio corresponds to value -1, ratio -1 Bid/+3 Ask corresponds to value 1. |
| StopsLevel | Integer | The price band, within which the group is not allowed to place stop orders for a symbol. |
| FreezeLevel | Integer | The price band, within which it is not allowed to modify orders and positions for the group. |
| VolumeMin | Integer | The minimum volume of trade operations for a symbol for the group. One unit corresponds to 1/10000 lot. |
| VolumeMinExt | Integer | The minimum volume (with extended accuracy) of trade operations for a symbol for the group. One unit corresponds to 1/100000000 lot. |
| VolumeMax | Integer | The maximum volume of trade operations for a symbol for the group. One unit corresponds to 1/10000 lot. |
| VolumeMaxExt | Integer | The maximum volume (with extended accuracy) of trade operations for a symbol for the group. One unit corresponds to 1/100000000 lot. |
| VolumeStep | Integer | The step of change of trade operations volume for a symbol for the group. One unit corresponds to 1/10000 lot. |
| VolumeStepExt | Integer | The step of change of trade operations volume (with extended accuracy) for a symbol for the group. One unit corresponds to 1/100000000 lot. |
| VolumeLimit | Integer | The maximum allowed aggregate volume of positions and orders for a symbol in one direction for this group. One unit corresponds to 1/10000 lot. |
| VolumeLimitExt | Integer | The maximum aggregate volume (with extended accuracy) of positions and orders for a symbol for this group. One unit corresponds to 1/100000000 lot. |
| MarginFlags | Integer | The additional modes of symbol margin checking for the group. Passed in a value of theEnMarginFlagsenumeration. |
| MarginInitial | Float | The size of initial symbol margin for the group. |
| MarginMaintenance | Float | The size of symbol maintenance margin for the group. |
| MarginInitialBuyLimit | Float | The initial margin rate for Buy Limit orders. |
| MarginInitialSellLimit | Float | The initial margin rate for Sell Limit orders. |
| MarginInitialBuyStop | Float | The initial margin rate for Buy Stop orders. |
| MarginInitialSellStop | Float | The initial margin rate for Sell Stop orders. |
| MarginInitialBuyStopLimit | Float | The initial margin rate for Buy Stop Limit orders. |
| MarginInitialSellStopLimit | Float | The initial margin rate for Sell Stop Limit orders. |
| MarginMaintenanceBuy | Float | The maintenance margin rate for market Buy orders. |
| MarginMaintenanceSell | Float | The maintenance margin rate for market Sell orders. |
| MarginMaintenanceBuyLimit | Float | The maintenance margin rate for Buy Limit orders. |
| MarginMaintenanceSellLimit | Float | The maintenance margin rate for Sell Limit orders. |
| MarginMaintenanceBuyStop | Float | The maintenance margin rate for Buy Stop orders. |
| MarginMaintenanceSellStop | Float | The maintenance margin rate for Sell Stop orders. |
| MarginMaintenanceBuyStopLimit | Float | The maintenance margin rate for Buy Stop Limit orders. |
| MarginMaintenanceSellStopLimit | Float | The maintenance margin rate for Sell Stop Limit orders. |
| MarginCurrency | String | Currency margin rate. |
| MarginLiquidity | Float | The liquidity rate of the symbol for the group. It determines the amount of the current value of an asset for the specified financial instrument, which will be taken into account as collateral (accounted for in client's equity). |
| MarginHedged | Float | The hedged margin value. |
| SwapMode | Integer | The swap calculation mode for a certain symbol for the group. Passed in a value of theEnSwapModeenumeration. |
| SwapLong | Float | The long position swap for a symbol for the group. |
| SwapShort | Float | The short position swap for a symbol for the group. |
| SwapYearDay | Integer | The number of days in a year used in calculating swap percent for a given group. Passed by theEnSwapDaysenumeration value. |
| SwapFlags | Integer | Additional swap settings by symbol for the given group. Passed by theEnSwapFlagsenumeration value. |
| SwapRateSunday | Float | Sunday swap multiplier in symbol settings for the given group. |
| SwapRateMonday | Float | Monday swap multiplier in symbol settings for the given group. |
| SwapRateTuesday | Float | Tuesday swap multiplier in symbol settings for the given group. |
| SwapRateWednesday | Float | Wednesday swap multiplier in symbol settings for the given group. |
| SwapRateThursday | Float | Thursday swap multiplier in symbol settings for the given group. |
| SwapRateFriday | Float | Friday swap multiplier in symbol settings for the given group. |
| SwapRateSaturday | Float | Saturday swap multiplier in symbol settings for the given group. |
| RETimeout | Integer | Time in seconds during which the price issued by a dealer in the request execution mode is valid. |
| IECheckMode | Integer | The mode of checking during instant execution set for a group. Passed in a value of theEnInstantModeenumeration. |
| IETimeout | Integer | The maximum allowed difference between the time of arrival of the price, at which the client places an order, and the time of the last price. The timeout is specified in seconds. |
| IESlipProfit | Integer | The maximum allowed slippage in the profitable direction during instant execution. |
| IESlipLosing | Integer | The maximum allowed slippage in the loss direction during instant execution. |
| IEVolumeMax | Integer | The maximum volume of a trade operation that can be executed in the instant execution mode. One unit corresponds to 1/10000 lot. |
| IEVolumeMaxExt | Integer | The maximum volume (with extended accuracy) of a trade operation that can be executed in the instant execution mode. One unit corresponds to 1/100000000 lot. |
| IEFlags | Integer | Instant execution flags. They are passed using the EnInstantFlags enumeration. |
| OrderFlags | Integer | The flags of order types that are allowed for the symbol. Passed in a value of theEnOrderFlagsenumeration (sum of values of appropriate flags). |
| PermissionsFlags | Integer | Flags for the group symbols. Passed in a value of theEnPermissionsFlagsenumeration (sum of values of appropriate flags). |
| PermissionsBookDepth | Integer | The number of orders in the Market Depth window allowed for this group. |
| REFlags | Integer | The flags of request execution for the group. |
| Config_Index | Integer | The index number of the configuration in the list, starting from 0. |

---

## mt5_history_sync

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_history_sync

Price history synchronizationsettings are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Server_ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| Enable | Integer | Synchronization mode: 0 — disabled, 1 — enabled. |
| Server | String | The IP address or the domain name of the server, with which historical data is synchronized. |
| ServerType | Integer | The type of the server with which historical data is synchronized. Passed as a value of theEnHistorySyncServerenumeration. |
| Mode | Integer | History data synchronization mode. Passed as a value of theEnHistorySyncModeenumeration. |
| From | Integer | The beginning date of the period for which historical data is synchronized. Specified in seconds elapsed since 01/01/1970. |
| To | Integer | The ending date of the period for which historical data is synchronized. Specified in seconds elapsed since 01/01/1970. |
| TimeCorrect | Integer | Time zone correction for the synchronization server relative to the time zone of the platform. Indicated in minutes. Positive and negative values can be used to specify the correction. 0 means the mode of automatic correction of the time zone. |
| Flags | Integer | Data synchronization flags. Passed as a value of theEnHistorySyncFlagsenumeration. |
| Data | Integer | Data types for synchronization. Passed as a value of theEnHistoryDataenumeration. |
| Login | Integer | The trading account login used to connect to the server with which you synchronize the data. |

---

## mt5_history_sync_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_history_sync_symbols

List of symbols specified in theprice history synchronizationsetting is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol_ID | Integer | Primary key. A unique record identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Server_ID | Integer | Identifier of theconfiguration, to which the symbol belongs. |
| Path | String | Path to the symbol. |

---

## mt5_holidays

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_holidays

Data aboutholidaysis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Year | Integer | The year of a holiday. 0 stands for yearly holidays. |
| Month | Integer | Month of a holiday (1— January, 12 — December). |
| Day | Integer | Day of a holiday. |
| From | Integer | Holiday start time. Specified in a number of minutes from 00:00. For example, 600 corresponds to 10:00. |
| To | Integer | Holiday end time. Specified in a number of minutes from 00:00. For example, 1200corresponds to 20:00. |
| Description | String | Holiday description (no more than 128 symbols). |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Mode | Integer | Holiday mode. 0 — holiday disabled, 1 — enabled. |
| Symbols | String | The list of financial instruments or their groups, for which a holiday is valid. Instruments and groups are separated by comma, for example: "EURUSD,CFD\*". |

---

## mt5_leverage_rules

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_leverage_rules

Data on rules in thefloating leverageconfiguration is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Rule_ID | Integer | Unique identifier of the rule. |
| Leverage_ID | Integer | Identifier of the floating leverageconfigurationto which this rule applies. |
| Description | String | Description of the rule in the floating leverage configuration. |
| Path | String | Path to a symbol or group of symbols for which the floating leverage rule applies. |
| RangeMode | Integer | The level type for a rule in a floating leverage configuration. Passed using theEnRangeModeenumeration. |
| RangeValueCurrency | String | The currency to which the notional value of positions inRANGE_VALUE*modes is converted. |
| RangeValueCurrencyDigits | Integer | Number of decimal paces in RangeValueCurrency. |

---

## mt5_leverage_tiers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_leverage_tiers

Data on levels in the rules specified in thefloating leverageconfiguration is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Tier_ID | Integer | Primary key. A unique level identifier required for more optimal querying of its data from the database. The key is assigned automatically upon export. |
| Rule_ID | Integer | The identifier of theruleto which this level belongs. |
| RangeFrom | Float | The minimum range value for the level in the floating leverage rule. |
| RangeTo | Float | The maximum range value for the level in the floating leverage rule. |
| MarginRateInitial | Float | Initial margin rate for the level in the floating leverage rule. |
| MarginRateMaintenance | Float | Maintenance margin rate for the level in the floating leverage rule. |

---

## mt5_leverages

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_leverages

Floating leverageconfiguration data is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Leverage_ID | Integer | Primary key. Unique identifier of the floating leverage configuration. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been modified. |
| Flags | Integer | Currently not used. |

---

## mt5_managers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_managers

Data aboutmanager accountsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Primary key. The user login, based on which the manager account is created. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has changed. |
| Mailbox | String | The name of the manager's mailbox in the internal mailing system. |
| Server | Integer | The ID of the trade server to which the manager belongs. |
| RequestLimitLogs | Integer | The time period of system logs that are available to a manager:0 — unlimited1 — 1 month2 — 3 months3 — 6 months4 — 1 year5 — 2 years6 — 3 years |
| RequestLimitReports | Integer | The time period of reports that are available to a manager:0 — unlimited1 — 1 month2 — 3 months3 — 6 months4 — 1 year5 — 2 years6 — 3 years |
| Groups | String | The list of groups processed by the manager. The groups are separated by commas, for example: "demo\forex-netting,demo\forex-netting". |
| Access | String | The list of IP addresses, from which a manager is allowed to connect to the platform. Example: 192.168.0.1-192.168.0.10,192.168.0.12-192.168.0.20. |
| Right_Admin | Integer | Connection using the administrator terminal. |
| Right_Manager | Integer | Connection using the manager terminal. |
| Right_Cfg_Servers | Integer | Network configuration |
| Right_Cfg_Access | Integer | Configuration of the list of IP access. |
| Right_Cfg_Time | Integer | Configuration of the server working time. |
| Right_Cfg_Holidays | Integer | Configuration of holidays. |
| Right_Cfg_Groups | Integer | Configuration of groups. |
| Right_Cfg_Managers | Integer | Configuration of manager rights. |
| Right_Cfg_Requests | Integer | Configuration of the routing table. |
| Right_Cfg_Gateways | Integer | Configuration of gateways. |
| Right_Cfg_Plugins | Integer | Configuration of plugins. |
| Right_Cfg_Datafeeds | Integer | Configuration of data feeds. |
| Right_Cfg_Reports | Integer | Configuration of reports. |
| Right_Cfg_Symbols | Integer | Configuring the symbols. |
| Right_Cfg_Hst_Sync | Integer | Configuration of synchronization. |
| Right_Cfg_ECN | Integer | ECN configuration. |
| Right_Cfg_VPS | Integer | Configuring Sponsored VPS for traders. |
| Right_Cfg_Web_Services | Integer | Configuring integration with web services: SSL certificates and addresses for callback requests. |
| Right_Cfg_Funds | Integer | Configuring investment funds in the Administrator terminal |
| Right_Cfg_Messengers | Integer | Configuring integration with SMS providers and messengers in the Administrator terminal |
| Right_Cfg_KYC | Integer | Configuring integration with KYC services in the Administrator terminal |
| Right_Cfg_Automations | Integer | Configuring automatic actions for specified scenarios in the Administrator terminal. |
| Right_Cfg_Allocations | Integer | Accessing the Allocations section of the Administrator terminal. The section allows configuring groups, in which traders are able to open demo and preliminary real accounts directly from client terminals. |
| Right_Cfg_Corporate | Integer | Access tocorporate linksettings. |
| Right_Cfg_Payments | Integer | Configuring integration with payment systems. |
| Right_Cfg_Mails | Integer | Configuring integration with email services in the Administrator terminal. |
| Right_Srv_Journals | Integer | Access to server journals. |
| Right_Srv_Reports | Integer | Receiving automatic server reports. |
| Right_Charts | Integer | Editing history data on the server. |
| Right_Email | Integer | Sending internal emails. |
| Right_News | Integer | Permission to send newsletters. An administrator or manager can only send newsletters if his or her account belongs to a group created on the main trade server. |
| Right_Export | Integer | Ability to copy to the clipboard and export account, order, and other data from the Administrator and Manager terminals to external files. |
| Right_Techsupport | Integer | Access to the technical support tab in the administrator and manager terminals. The permission is obsolete and is no longer used. |
| Right_Market | Integer | Permission to access the Market of applications in the MetaTrader 5 Administrator. The permission is obsolete and is no longer used. |
| Right_Accountant | Integer | Permission to work with funds on accounts. |
| Right_Acc_Read | Integer | Access to accounts. |
| Right_Acc_Details_Name | Integer | Access to name details inaccounts. |
| Right_Acc_Details_Location | Integer | Access to location data in accounts: country, city, region, zip code. |
| Right_Acc_Details_Address | Integer | Access to address details inaccounts. |
| Right_Acc_Details_ID | Integer | Access to data on document numbers in accounts. |
| Right_Acc_Details_EMail | Integer | Access to email details in accounts. |
| Right_Acc_Details_Phone | Integer | Access to phone details in accounts. |
| Right_Acc_Details_General | Integer | Access to other data in accounts (language, status, comment, MetaQuotes ID, etc.). |
| Right_Acc_Technical | Integer | When combined with the "Show to regular managers" permission, provides greater convenience when working with various testing and technical accounts. Disable the "Enable visibility for regular managers" permission for all technical accounts, and then disable access to technical accounts for the managers who do not configure the platform. Otherwise, such technical accounts can be confusing for managers working with clients. |
| Right_Acc_Tech_Modify | Integer | Allows enabling and disabling the "Show to regular managers" and "Include in server reports" options for a trading account. Without this permission, the manager can only see the states of the relevant options, without the ability to change them (read-only). |
| Right_Acc_Manager | Integer | Account editing. |
| Right_Acc_Delete | Integer | Deleting client accounts via the administrator and manager terminals, and via the Manager API. The Right_Acc_Manager permission is required in order to enable this permission. |
| Right_Acc_Online | Integer | Getting the current client connections. |
| Right_Confirm_Actions | Integer | By default the manager terminal displays a confirmation dialog when performing balance operations on client accounts and closing multiple orders. A manager needs to enter a randomly generated sequence of characters in order to confirm the appropriate action. If this permission is disabled, the above actions will be performed immediately without any confirmation. |
| Right_Notifications | Integer | Permission to send push notifications to clients' mobile devices from the manager terminal. Messages are sent based on MetaQuotes ID, which is a unique user identifier. To obtain the ID, a user needs to install MetaTrader 5 Mobile foriPhoneandAndroid. For more information please read the MetaTrader 5 Manager user guide. |
| Right_Trades_Read | Integer | Viewing trading orders, deals and positions. This right affects the possibility to enable Right_Trades_Manager and Right_Trades_Dealer permissions. |
| Right_Trades_Manager | Integer | Changing any fields of orders, deals and positions in the administrator terminal, and changing position open prices in the manager terminal. |
| Right_Trades_Delete | Integer | Deleting any orders, deals and positions via the administrator and manager terminals, and via the Manager API. The Right_Trades_Manager permission is required in order to enable this permission. |
| Right_Trades_Dealer | Integer | The possibility to perform trading and dealing operations in the manager terminal. |
| Right_Trades_Supervisor | Integer | This right allows the manager to view the entire queue of requests received from groups of clients available to the manager, as well as to track processing of requests by other dealers in the manager terminal. Manager works in the "Supervisor" mode without connecting as a dealer in the manager terminal. After connecting as a dealer, the manager will only see the requests that are forwarded to him or her for processing in accordance with the routing rules. |
| Right_Quotes_Raw | Integer | If this permission is enabled, the "Show raw quotes" command will appear in the context menu of the Market Watch window in the manager terminal. With this permission, the manager can view quotes without considering spread difference settings set for the manager group. |
| Right_Quotes | Integer | Permission to throw in quotes |
| Right_Symbol_Details | Integer | Permission to change spread and execution mode. |
| Right_Risk_Manager | Integer | Permission to receive information about client's aggregate positions and company's coverage positions. |
| Right_Group_Margin | Integer | Permission to configure margin for groups in MetaTrader 5 Manager. |
| Right_Group_Commission | Integer | Permission to configure commissions for groups in MetaTrader 5 Manager. |
| Right_Reports | Integer | Permission to request and receive various reports on client operations. |
| Right_Finteza_Access | Integer | Access to theFinteza Analyticssection. |
| Right_Finteza_Websites | Integer | View Finteza data relating to websites in the Analytics section of the Manager terminal. |
| Right_Finteza_Campaigns | Integer | View Finteza data relating to marketing campaigns in the Analytics section of the Manager terminal. |
| Right_Finteza_Reports | Integer | The permission is currently not used. |
| Right_Clients_Access | Integer | Access to the Clients section in the Administrator and Manager terminals. |
| Right_Clients_Create | Integer | Permission to create new client records manually. |
| Right_Clients_Edit | Integer | Permission to edit client data, except for documents. |
| Right_Clients_Delete | Integer | PermiRight_Clients_KYCssion to delete client records. |
| Right_Clients_KYC | Integer | Permission to launch automated validation of client data viaintegrated KYC services. The permission affects the launching of verification from Manager and Administrator terminals, as well as from API. |
| Right_Clients_Details_Name | Integer | Access to name details inclients. |
| Right_Clients_Details_Location | Integer | Access to location data in clients: country, city, region, zip code. |
| Right_Clients_Details_Address | Integer | Access to address details in clients. |
| Right_Clients_Details_Id | Integer | Access to data on document numbers in clients. |
| Right_Clients_Details_Email | Integer | Access to email details in clients. |
| Right_Clients_Details_Phone | Integer | Access to phone details in clients. |
| Right_Clients_Details_General | Integer | Access to other data in clients (language, status, Lead Source, Lead Campaign, etc.). |
| Right_Documents_Access | Integer | Permission to view client documents. |
| Right_Documents_Create | Integer | Permission to add general information about documents in client records. |
| Right_Documents_Edit | Integer | Permission to edit general information about documents in client records. |
| Right_Documents_Delete | Integer | Permission to delete general information about documents from client records. |
| Right_Documents_Files_Add | Integer | Permission to add document files in client records. |
| Right_Documents_Files_Delete | Integer | Permission to delete document files from client records. |
| Right_Comments_Access | Integer | Permission to read comments to clients and their documents. |
| Right_Comments_Create | Integer | Permission to write comments to clients and their documents. |
| Right_Comments_Delete | Integer | Permission to delete comments to clients and their documents. |
| Right_Admin_Computer | Integer | Access to the server machine administration menu in the Network section of the Administrator terminal |
| Right_Subscriptions_View | Integer | Permission to view existing settings in the Subscriptions section in the Administrator terminal, as well as access to subscription statistics. |
| Right_Subscriptions_Edit | Integer | Permission to create, edit and remove settings in the Subscriptions section of the Administrator terminal. |
| Right_Payments_Access | Integer | Permission to view current and processedpaymentsand payment accounts. |
| Right_Payments_Process | Integer | Permission to confirm and reject paymentsprocessed manually via the Manager terminal. |
| Right_Payments_Edit | Integer | Permission to edit current and processed payments and payment accounts. |
| Right_Payments_Delete | Integer | Permission to delete current and processed payments and payment accounts. |
| Right_Ultency_Access | Integer | Permission to view Ultency settings, includingprovider gallery,provider symbols,aggregated symbols,translations, androuting. |
| Right_Ultency_Edit | Integer | Permission to edit Ultency settings (listed above), including ability to add new liquidity providers. |
| Right_Ultency_Delete | Integer | Permission to delete Ultency settings (listed above). |
| Right_Ultency_Servicedesk | Integer | Permission to use thebuilt-in communication system. |

---

## mt5_messengers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_messengers

This table stores exported data related tomessengerandSMS providersettings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Messenger_ID | Integer | Primary key. A unique identifier of the configuration. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Sender | String | Sender name in the messenger configuration. |
| ProviderType | Integer | Type of message service provider in the messenger configuration. Passed using theEnProviderTypeenumeration. |
| ProviderAddress | String | Server address of the provider in the messenger configuration. |
| ProviderLogin | String | Login of the account used to send messages via the messenger. |
| ProviderPassword | String | Password of the account used to send messages via the messenger. |
| ProviderToken | String | Authentication token used to send messages via the messenger. |
| ProviderSubId | String | Sender ID used to send messages via the messenger. |
| ProviderCurrency | String | Currency in which the provider's services are billed. |
| ProviderCurrecnyRate | Float | Conversion rate of the provider's service currency to USD. |
| Flags | Integer | Additional messenger settings. Passed using theEnFlagsenumeration. |
| MessageFormat | String | Template used to send messages through this messenger. |

---

## mt5_messenger_countries

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_messenger_countries

This table stores exported data related to country settings formessengersandSMS providers. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Country_ID | Integer | Primary key. A unique identifier of the setting. |
| Messenger_ID | Integer | Identifier of the configuration associated with this setting. |
| PhoneCode | Integer | Country phone code. |
| MessageFormat | String | Message template used for this country. |

---

## mt5_messenger_groups

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_messenger_groups

This table stores exported data related to group settings formessengersandSMS providers. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Group_ID | Integer | Primary key. A unique identifier of the setting. |
| Messenger_ID | Integer | Identifier of the configuration associated with this setting. |
| Group | String | Full path to the group. |
| Sender | String | Message sender name. |

---

## mt5_network

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network

Data on the platformservers' general settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Type | Integer | Server type. |
| Address | String | Server address. |
| Port | String | Server port. |
| Adapter | String | Name of the currently used network controller. |
| ServiceTime | Integer | Service time (time of optimization) when various operations aimed at increasing the performance and reliability of the platform are conducted. Specified in a number of minutes from 00:00. For example, 600 corresponds to 10:00. |
| FailoverMode | Integer | Automaticfailover modes:0 — failover disabled1 — server is unavailable for most access servers2 — server is unavailable for all access servers |
| FailoverTimeout | Integer | Time in seconds, during which the server should be unavailable for monitoring servers to start switching to the backup server. |
| Adapters | String | List of all available network controllers on PC (comma-separated). |
| Addresses | String | List of available addresses for outgoing connections from this server (comma-separated). |
| Binds | String | List of listen addresses (comma-separated). |
| Points | String | List of public access points, via which connections are to be accepted. |
| Version | Integer | Server version. |
| Build | Integer | Server build. |
| BuildDate | String | Server build date. |
| SysConnection | Integer | Status of a server connection to the main trade server. |
| SysLastBoot | DateTime | Time of the last server boot in the YYYY-MM-DD HH:MM:SS.MSC format. |
| SysOsName | String | Operating system of the computer running the server. |
| SysCpuName | String | Processor type of the computer that is running the server. |
| SysCpuNumber | Integer | Number of CPU cores. |
| SysBits | Integer | Operating system bits:32 — 32 bits64 — 64 bits0 — other |
| SysMemoryTotal | Integer | The total amount of RAM in megabytes. |
| SysMemoryFree | Integer | The amount of free memory in megabytes. |
| SysMemoryCritical | Integer | The critical amount of free memory in megabytes. |
| SysHddSize | Integer | Total volume of a disk in megabytes. |
| SysHddFree | Integer | Free memory on the disk in megabytes. |
| SysHddCritical | Integer | Critical amount of free memory on the disk in megabytes. |
| SysHddFragmentation | Integer | The current level of fragmentation of the server files in percentage. |
| SysHddFragCritical | Integer | The critical level of fragmentation of the server files in percentage. |
| SysDefragRecommend | Integer | The flag indicating that the operating system recommends defragmenting the disk:0 — no recommendation1 — recommendation is present |
| SysHddReadSpeed | Integer | The current speed of data reading from the disk in megabytes per second. |
| SysHddReadCritical | Integer | The critical speed of data reading from the disk in megabytes per second. |
| SysHddWriteSpeed | Integer | The current speed of saving data to the disk in megabytes per second. |
| SysHddWriteCritical | Integer | The critical speed of saving data to the disk in megabytes per second. |
| PerfConnectsMax | Integer | The maximum number of simultaneous connections to a server that has been achieved during the day. |
| PerfConnectsCritical | Integer | Critical number of simultaneous connections to the server. |
| PerfCpuMax | Integer | Get the maximum level of CPU usage in percentage for the current day. |
| PerfCpuCritical | Integer | Get the critical level of CPU usage in percentage. |
| PerfMemoryMin | Integer | The minimum size of free random access and virtual memory in megabytes per day. |
| PerfMemoryCritical | Integer | The critical amount of free memory in megabytes. |
| PerfMemBlockMin | Integer | The minimum value of the maximum memory block in megabytes per day. |
| PerfMemBlockCritical | Integer | The critical value of the maximum memory block in megabytes per day. |
| PerfNetworkMax | Integer | The maximum level of network usage in kilobytes per second for the current day. |
| PerfNetworkCritical | Integer | The critical level of network usage in kilobytes per second. |
| PerfSocketsMax | Integer | The maximum number of active sockets per day. |
| PerfSocketsCritial | Integer | The critical number of active sockets. |

---

## mt5_network_access_servers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_access_servers

Data on theaccess servers settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| Priority | Integer | Base priority of the access server from 0 to 15. The special priority 255 (idle) designed to create backup access servers is possible as well. |
| AntifloodEnable | Integer | Antiflood control: 0 — disabled, 1 — enabled. |
| AntifloodConnects | Integer | The maximum number of connections from one IP address for a certain period of time, after which the address is temporarily blocked. |
| AntifloodErrors | Integer | The maximum number of incorrect connections, after which the IP address is temporarily blocked. |
| NewsMaxCount | Integer | The maximum number of news that can be stored on the access server. |
| BalancingConnections | Integer | The current number of connections. |
| BalancingPriority | Integer | The current priority of the access server. |
| AccessMask | Integer | The allowed types of connection to the access server. Set as a sum of flag values:1 — client connections.2 — manager connections.4 — administrator connections.8 — connections via the Client API.16 — connections via the Manager API.32 — connections via the Web API.For example, the value of 63 means that all connection types are allowed. |
| AccessFlags | Integer | Additional server accessing flags:1 — the access server ishidden from all terminalsbut is available for connection. |
| Servers | String | IDs of trade servers (comma-separated), the connection to which is implemented through this access server. |

---

## mt5_network_antiddos

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_antiddos

Anti DDoS serversettings are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| Priority | Integer | Base server priority from 0 to 15. There's also a special priority of 255 (idle), designed for creating backup Anti DDoS servers. |
| AccessMask | Integer | Allowed types of connection to the server. Passed as a value of theEnAccessMaskenumeration. |

---

## mt5_network_backup_folders

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_backup_folders

Data on thebacked up custom directoriesis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Folder_ID | Integer | Unique entry ID. |
| Login | Integer | Backup server ID. |
| Folder | String | The path to the backed up folder relative to the backup server installation directory. |
| Masks | String | List of copied files (comma-separated). Files can be specified by masks. |
| Filter | String | List of ignored files (comma-separated). Files can be specified by masks. |

---

## mt5_network_backup_servers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_backup_servers

Data on thebackup servers settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| PairrServer | Integer | ID of the server to backup. |
| BackupFlags | Integer | Backup settings. The settings are specified as a sum of flags:1 — enables backup.2 — enables the backup of tick data.4 — enables the possibility to use the server for the automatic Failover, with which the system switches to this backup server.8 — enables synchronization of logs with the primary server. |
| BackupPath | String | The path to save backups. |
| BackupPeriod | Integer | Backup frequency:0 — no periodic backups1 — every 15 minutes2 — every 30 minutes3 — every hour4 — every 4 hours5 — every day |
| BackupTtl | Integer | Period to keep backups:1 — one day2 — three days3 — one week4 — one month5 — three months6 — six months |
| BackupTimeFull | Integer | Time of creating full backup copies in minutes since 00:00. |
| BackupLastStartup | DateTime | The last backup copy creation time when launching the server in the YYYY-MM-DD HH:MM:SS.MSC format. |
| BackupLastFull | DateTime | The last full backup copy creation time in the YYYY-MM-DD HH:MM:SS.MSC format. |
| BackupLastArchive | DateTime | The last increment backup copy creation time in the YYYY-MM-DD HH:MM:SS.MSC format. |
| BackupLastSync | DateTime | The time of the last successful synchronization with the backed up server in the YYYY-MM-DD HH:MM:SS.MSC format. |
| SqlMode | Integer | Mode of exporting data to an SQL database:0 — export disabled1 — export to Microsoft SQL Server2 — export to FireBird3 — export to MySQL4 — export to Oracle |
| SqlServer | String | The address of the server the database is installed on. |
| SqlFolder | String | The name of the SQL database the data is exported to. |
| SqlFlags | Integer | Additional settings of data export to an SQL database. Defined by the sum of flags:1 — export trade history to separate tables.2 — do not export accounts and trade operations of demo groupsFor example, the value of 3 means that both settings are enabled. |
| SqlPeriod | Integer | The frequency of price and profit data export. |
| SQLExportLastSync | Integer | The time of the last full synchronization of databases and platform configurations with the SQL database. Specified in seconds since 01.01.1970. If data export is disabled or synchronization is in progress, the value is 0. The full synchronization is launched when a backup server is started or after connection to the SQL database or to the trading server is lost. After synchronization, the SQL database is updated in real time in accordance with the transactions of changes in the platform databases. |

---

## mt5_network_history_servers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_history_servers

Data on thehistory server settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| DatafeedsTimeout | Integer | Timeout of data feeds before switching to other ones. Specified in seconds. |
| NewsMax | Integer | The maximum number of news that can be stored on the history server. |

---

## mt5_network_trade_servers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_network_trade_servers

Data on thetrade servers settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Server ID. |
| DemoMode | Integer | Mode of demo account allocation:0 — creation of demo accounts is disabled.1 — prolong the period of demo accounts after connection.2 — demo accounts with a fixed expiration date. |
| DemoPeriod | Integer | The validity of demo accounts. |
| OvernightMode | Integer | The overnight mode. |
| OvernightTime | Integer | The time of transition to the next day in minutes after 00:00. |
| OvernightTimeLast | DateTime | The time of the last transition to the next day in the YYYY-MM-DD HH:MM:SS.MSC format. |
| OvernightTimePrev | DateTime | The time of the penultimate transition to the next day in the YYYY-MM-DD HH:MM:SS.MSC format. |
| OvernightDays | Integer | Schedule of operations related to the trading day closure. Set as a sum of flags:0x00000001 — Sunday0x00000002 — Monday0x00000004 — Tuesday0x00000008 — Wednesday0x00000010 — Thursday0x00000020 — Friday0x00000040 — SaturdayFurther flags specify days, on which swaps are charged:0x00000080 — Sunday0x00000100 — Monday0x00000200 — Tuesday0x00000400 — Wednesday0x00000800 — Thursday0x00001000 — Friday0x00002000 — Saturday |
| OvermonthMode | Integer | The overmonth mode:0 — on the last day of the month.1 — on the first day of the month. |
| OvermonthTimeLast | DateTime | The time of the last transition to the next month in the YYYY-MM-DD HH:MM:SS.MSC format. |
| OvermonthTimePrev | DateTime | The time of the penultimate transition to the next month in the YYYY-MM-DD HH:MM:SS.MSC format. |
| TotalUsers | Integer | The total number of client accounts on the trade server. |
| TotalUsersReal | Integer | The total number of real clients on the trade server. |
| TotalDeals | Integer | The total number of deals executed on the trade server. |
| TotalOrders | Integer | The total number of active orders placed on the trade server. |
| TotalOrdersHistory | Integer | The total number of orders in the history on the trade server. |
| TotalPositions | Integer | The total number of positions on the trade server. |
| LoginsRange | String | Account ranges on the trade server. For example, 1000-1000000,2000001-2999001. |
| LoginsRangeUsed | String | Ranges of actually used logins from LoginsRange.  For example, 1000-1004,0-0. |
| OrdersRange | String | Order ticket ranges on the trade server. For example, 1-1000000,2000001-2999001. |
| OrdersRangeUsed | String | Ranges of actually used order tickets from OrdersRange. For example, 1-53,0-0. |
| DealsRange | String | Trade ticket ranges on the trade server. For example, 1-1000000,2000001-2999001. |
| DealsRangeUsed | String | Ranges of actually used trade tickets and DealsRange. For example, 1-56,0-0. |

---

## mt5_orders

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_orders

Data on openordersis exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Order | Integer | Primary key. Order ticket. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| ExternalID | String | The order ID in external trading systems. |
| Login | Integer | The login of the client, to whom the order belongs. |
| Dealer | Integer | The login of a dealer, who has processed an order. |
| Symbol | String | The symbol of an order. |
| Digits | Integer | The number of decimal places in the price of an order. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has placed the order. |
| ContractSize | Float | The contract size of the symbol, for which an order was placed. |
| State | Integer | The current state of an order. Passed as a value of theEnOrderModeenumeration. |
| Reason | Integer | The reason for placing the order. Passed as a value of theEnOrderReasonenumeration. |
| TimeSetup | DateTime | Order placement time in the YYYY-MM-DD HH:MM:SS format. |
| TimeSetupMsc | DateTime | Order placement time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| TimeExpiration | DateTime | Order expiration time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDone | DateTime | Order execution time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDoneMsc | DateTime | Order execution time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| ModifyFlags | Integer | The order modification flags. Passed as a value of theEnTradeModifyFlagsenumeration (sum of values of appropriate flags). |
| Type | Integer | Order type. Passed as a value of theEnOrderTypeenumeration. |
| TypeFill | Integer | Order filling type. Passed as a value of theEnOrderFillingenumeration. |
| TypeTime | Integer | Order expiration type. Passed in a value of theEnOrderTimeenumeration. |
| PriceOrder | Float | Order price. |
| PriceTrigger | Float | The order triggering price. |
| PriceCurrent | Float | The current price of the symbol, for which an order has been placed. |
| PriceSL | Float | The Stop Loss level of an order. |
| PriceTP | Float | The Take Profit level of an order. |
| VolumeInitial | Integer | The initial order volume. One unit corresponds to 1/10000 lot. |
| VolumeInitialExt | Integer | The initial order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeCurrent | Integer | The current unfilled volume of an order. One unit corresponds to 1/10000 lot. |
| VolumeCurrentExt | Integer | The current unfilled order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| ExpertID | Integer | The ID of the Expert Advisor that has placed the order. |
| PositionID | Integer | The position ID (ticket) set in the order. |
| PositionByID | Integer | The opposite position ID (ticket) set in the order. The property is set for Close By operations (OP_CLOSE_BY). The ticket of the position that is closed by the opposite one is set in PositionID. |
| Comment | String | A comment to an order. |
| ActivationMode | Integer | Order activation type. Passed in a value of theEnOrderActivationenumeration. |
| ActivationTime | DateTime | Order activation time in the YYYY-MM-DD HH:MM:SS format. |
| ActivationPrice | Float | The price, at which the order was activated. |
| ActivationFlags | Integer | Order activation flags. Passed as a value of theEnTradeActivationFlagsenumeration (sum of values of appropriate flags). |
| RateMargin | Float | The rate of conversion of the margin currency of the symbol to the deposit currency of the user, which is used when calculating the margin requirements for the order. |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_orders_history

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_history

Data on closedordersis exported to the table. If "Export history orders and deals into separate tables by years"option is enabled in settings, closed orders for each year are exported to a separate table. A year is specified in the table heading, for example, mt5_orders_2012. If the option is disabled, all closed orders are exported to a single mt5_orders_history table.

| Name | Type | Description |
|------|------|-------------|
| Order | Integer | Primary key. Order ticket. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| ExternalID | String | The order ID in external trading systems. |
| Login | Integer | The login of the client, to whom the order belongs. |
| Dealer | Integer | The login of a dealer, who has processed an order. |
| Symbol | String | The symbol of an order. |
| Digits | Integer | The number of decimal places in the price of an order. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has placed the order. |
| ContractSize | Float | The contract size of the symbol, for which an order was placed. |
| State | Integer | The current state of an order. Passed as a value of theEnOrderModeenumeration. |
| Reason | Integer | The reason for placing the order. Passed as a value of theEnOrderReasonenumeration. |
| TimeSetup | DateTime | Order placement time in the YYYY-MM-DD HH:MM:SS format. |
| TimeSetupMsc | Integer | Order placement time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| TimeExpiration | DateTime | Order expiration time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDone | DateTime | Order execution time in the YYYY-MM-DD HH:MM:SS format. |
| TimeDoneMsc | Integer | Order execution time in milliseconds in the YYYY-MM-DD HH:MM:SS.MS format. |
| Type | Integer | Order type. Passed as a value of theEnOrderTypeenumeration. |
| TypeFill | Integer | Order filling type. Passed as a value of theEnOrderFillingenumeration. |
| TypeTime | Integer | Order expiration type. Passed in a value of theEnOrderTimeenumeration. |
| PriceOrder | Float | Order price. |
| PriceTrigger | Float | The order triggering price. |
| PriceCurrent | Float | The current price of the symbol, for which an order has been placed. |
| PriceSL | Float | The Stop Loss level of an order. |
| PriceTP | Float | The Take Profit level of an order. |
| VolumeInitial | Integer | The initial order volume. One unit corresponds to 1/10000 lot. |
| VolumeInitialExt | Integer | The initial order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeCurrent | Integer | The current unfilled volume of an order. One unit corresponds to 1/10000 lot. |
| VolumeCurrentExt | Integer | The current unfilled order volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| ExpertID | Integer | The ID of the Expert Advisor that has placed the order. |
| PositionID | Integer | The position ID (ticket) set in the order. |
| PositionByID | Integer | The opposite position ID (ticket) set in the order. The property is set for Close By operations (OP_CLOSE_BY). The ticket of the position that is closed by the opposite one is set in PositionID. |
| Comment | String | A comment to an order. |
| ActivationMode | Integer number | Order activation type. Passed in a value of theEnOrderActivationenumeration. |
| ActivationTime | DateTime | Order activation time in the YYYY-MM-DD HH:MM:SS format. |
| ActivationPrice | Fractional number | The price, at which the order was activated. |
| ActivationFlags | Integer number | Order activation flags. Passed as a value of theEnTradeActivationFlagsenumeration (sum of values of appropriate flags). |
| RateMargin | Fractional number | The rate of conversion of the margin currency of the symbol to the deposit currency of the user, which is used when calculating the margin requirements for the order. |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_pay_rules

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_rules

This table stores exported data related topayment processing rulesettings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| PaymentRule_ID | Integer | Primary key. Unique identifier of the rule. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Mode |  | Rule status:0 — disabled1 — enabled |
| Payment |  | Currently unused. |
| Flags |  | Currently unused. |
| Action |  | The action to be applied to the transaction that matches the rule conditions. Passed using theEnActionenumeration. |
| ActionDesc |  | Rule description. |

---

## mt5_pay_rule_conditions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_rule_conditions

This table stores exported data related to theconditionsspecified in payment processing rules. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Condition_ID | Integer | Primary key. A unique identifier of the condition. |
| PaymentRule_ID | Integer | Identifier of the rule to which the condition applies |
| Condition | Integer | Condition type. Passed using theEnConditionenumeration. |
| Rule | Integer | The method used to compare the condition with the specified value. Passed using theEnConditionRuleenumeration. |
| ValueString | String | A string value for the condition. For example, for the "Symbols" condition, the field will contain symbol or symbol group names. |
| ValueInt | Integer | An int value for the condition. |
| ValueUInt | Integer | A uint value for the condition. |
| ValueFloat | Float | A float value for the condition. |

---

## mt5_pay_wallets

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_wallets

The table stores exported information aboutpayment wallets. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| PaymentWallet_ID | Integer | Primary key. A unique identifier of the wallet configuration. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Server | Integer | Identifier of the trade server with which the configuration is associated. |
| Provider | String | Provider name. |
| Enable | Integer | Wallet operating mode: 0 — disabled, 1 — enabled. |
| Login | String | Username or token used to connect to the payment provider. |
| Actions | Integer | Transaction types available for the wallet. Passed using theEnPaymentProviderActionFlagsenumeration. |
| Flags | Integer | Additional wallet parameters. Passed using theEnFlagsenumeration. |

---

## mt5_pay_wallet_commissions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_wallet_commissions

The table stores exported data on commission settings inpayment wallets. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Commission_ID | Integer | Primary key. A unique identifier of the commission setting. |
| PaymentWallet_ID | Integer | Primary key. A unique identifier of the wallet configuration. |
| Mode | Integer | Commission calculation mode. Passed using theEnCommissionModeenumeration. |
| Entry | Integer | Commission calculation mode depending on the transaction type. Passed using theEnCommissionModeenumeration. |
| Value | Integer | Commission sum. Commission units depend on the commission Mode. |
| RangeFrom | Float | Minimum transaction amount for which this commission will be charged. |
| RangeTo | Float | Maximum transaction amount for which this commission will be charged. |
| Minimal | Float | Minimum amount of commission charged. The value is specified in the group deposit currency. |
| Maximal | Float | Maximum amount of commission charged. The value is specified in the group deposit currency. |
| Currency | String | Commission calculation currency. Used for theCOMM_MONEY_SPECIFIEDmode. |

---

## mt5_pay_wallet_countries

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_wallet_countries

The table stores exported data on country settings inpayment wallets. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Commission_ID | Integer | Primary key. A unique identifier of the country setting. |
| PaymentWallet_ID | Integer | Wallet configuration ID to which the country settings apply. |
| Country | String | Two-letter names of the countries for which the wallet is available. |

---

## mt5_pay_wallet_groups

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_wallet_groups

The table stores exported data on group settings inpayment wallets. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Group_ID | Integer | Primary key. A unique identifier of the group setting. |
| PaymentWallet_ID | Integer | Wallet configuration ID to which the group settings apply. |
| Group | String | The name of the group for which the wallet is available. |

---

## mt5_pay_wallet_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_pay_wallet_params

The table stores exported data on additional parameters ofpayment wallets. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Param_ID | Integer | Primary key. A unique identifier of the parameter. |
| PaymentWallet_ID | Integer | Wallet configuration ID to which the parameters apply. |
| Type | Integer | Parameter type:0 — string1 — integer2 — floating-point number3 — time4 — date5 — date and time6 — list of groups7 — list of symbols8 — Boolean9 — color |
| Value | String | Parameter value. |

---

## mt5_payments

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_payments

The table stores exported data onactive payments. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Payment_ID | Integer | Primary key. A unique identifier of the parameter. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Action | Integer | Transaction type. Passed using theEnPaymentActionenumeration. |
| State | Integer | Transaction status. Passed using theEnPaymentStateenumeration. |
| TimeCreated | DateTime | Transaction creation time. |
| TimeDone | DateTime | Transaction execution time. |
| WalletType | String | Name of the payment provider. |
| WalletName | String | Name of the wallet via which the transaction is performed. |
| Description | String | Payment description. |
| IP | String | IP address from which the transaction is performed. |
| Locale | String | Name of the region from which the transaction is performed. |
| PolingTime | DateTime | Time of the last data request from the payment system. |
| PolingCounter | Integer | Number of data requests from the payment system. |
| Login | Integer | Account number. |
| Manager | Integer | Login of the manager who processed the payment. |
| DealID | Integer | Ticket of the deal used to post the payment to the trading account. |
| MailID | Integer | User's email address. |
| TaskID | Integer | Identifier of the associated task. Currently unused. |
| Invoice | String | Account number. |
| UserCurrency | String | Account deposit currency. |
| UserCurrencyDigits | Integer | Number of decimal places in the account's deposit currency. |
| UserAmount | Float | Transaction amount requested by the client. |
| UserCommission | Float | Commission charged by the broker according to the settings. |
| WalletCurrency | String | Currency selected by the user in the client terminal when initiating the transaction. |
| WalletCurrencyDigits | Integer | Number of decimal places in the currency selected by the user. |
| WalletAmount | Float | Transaction amount on the payment provider's side. |
| WalletCommission | Float | Payment provider's commission for the transaction. |
| ConversionRate | Float | Exchange rate used to convert the amount from the client's currency into the payment system's currency (or vice versa). |
| ExternalID | Integer | Transaction identifier assigned by the payment system. |
| ExernalErrorCode | Integer | Error code returned by the payment system. |
| ExernalErrorDesc | String | Error description returned by the payment system. |
| PaymentType | Integer | Payment method. Passed using theEnPaymentTypeenumeration. |
| Flags | Integer | Additional wallet flags. Passed using theEnPaymentFlagsenumeration. |
| ClientType | Integer | Client type that initiated the payment. Passed using theEnUsersConnectionTypesenumeration. |
| CustomerFirstName | String | Client's first name. |
| CustomerLastName | String | Client's last name. |
| CustomerBirthDate | DateTime | Client's date of birth. |
| CustomerEmail | String | Client's email. |
| CustomerPhone | String | Client's phone number. |
| CustomerPhoneHome | String | Client's home phone number. |
| CustomerPhoneWork | String | Client's work phone number. |
| CustomerFullName | String | Client's full name. |
| CustomerTIN | String | Client's TIN. |
| CustomerCPF | String | Client's CPF (for Portugal). |
| CustomerDocumentType | String | Client's document type. |
| CustomerDocumentNumber | String | Client's document number. |
| EwalletAccount | String | Account in an electronic payment system. |
| EwalletEmail | String | Mailbox in an electronic payment system. |
| EwalletPhone | String | Phone number in an electronic payment system. |
| EwalletLogin | String | Login in an electronic payment system. |
| BankBranch | String | Bank branch. |
| BankCode | String | Bank code. |
| BankName | String | Bank name. |
| BankAccount | String | Bank account number. |
| BankAccountName | String | Bank account holder's name. |
| BankAccountType | String | Bank account type. |
| BankTaxReasonCode | String | Tax registration reason code. |
| BankAddressLine1 | String | Account holder's address. |
| BankAddressLine2 | String | Account holder's address. |
| BankAddressCity | String | Account holder's city. |
| BankAddressCountry | String | Account holder's country. |
| BankAddressState | String | Account holder's region. |
| BankAddressPostcode | String | Account holder's postal code. |
| BillingAddressLine1 | String | Billing address. |
| BillingAddressLine2 | String | Billing address. |
| BillingAddressCity | String | Billing city. |
| BillingAddressCountry | String | Billing country. |
| BillingAddressState | String | Billing region. |
| BillingAddressPostcode | String | Billing postal code. |
| LivingAddressLine1 | String | Residential address. |
| LivingAddressLine2 | String | Residential address. |
| LivingAddressCity | String | City of residence. |
| LivingAddressCountry | String | Country of Residence. |
| LivingAddressState | String | Region of residence. |
| LivingAddressPostcode | String | Postal code at the place of residence. |
| PaymentDetails | String | Payment description. Used by some systems. |
| PaymentAccountID | Integer | Account identifier. Used by some systems. |
| PaymentPixKey | String | Pix payment system key. |
| MobileOperatorName | String | Mobile operator name. |
| MobileOperatorCode | String | Mobile operator code. |
| CryptoChain | String | Crypto chain. |
| CryptoToken | String | Crypto token. |
| CryptoAddress | String | Crypto address. |
| CryptoDestination | String | Crypto destination tag. |
| CryptoTransaction | String | Crypto transaction. |
| BeneficiaryName | String | Recipient's name. |
| BeneficiaryAddressLine1 | String | Recipient's address. |
| BeneficiaryAddressLine2 | String | Recipient's address. |
| BeneficiaryAddressCity | String | Recipient's city. |
| BeneficiaryAddressCountry | String | Recipient's country. |
| BeneficiaryAddressState | String | Recipient's region. |
| BeneficiaryAddressPostcode | String | Recipient's postal code. |
| BeneficiaryBankBranch | String | Recipient bank branch. |
| BeneficiaryBankCode | String | Recipient bank code. |
| BeneficiaryBankName | String | Recipient bank name. |
| BeneficiaryBankAccount | String | Recipient's bank account number. |
| BeneficiaryBankAccountName | String | Recipient's bank account holder name. |
| BeneficiaryBankAccountType | String | Recipient's bank account type. |
| BeneficiaryBankTaxReasonCode | String | Recipient's tax registration reason code. |
| BeneficiaryBankAddressLine1 | String | Recipient bank address. |
| BeneficiaryBankAddressLine2 | String | Recipient bank address. |
| BeneficiaryBankAddressCity | String | Recipient bank city. |
| BeneficiaryBankAddressCountry | String | Recipient bank country. |
| BeneficiaryBankAddressState | String | Recipient bank region. |
| BeneficiaryBankAddressPostcode | String | Recipient bank postal code. |

---

## mt5_payments_history

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_payment_history

The table stores exportedpayment historydata. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Payment_ID | Integer | Primary key. A unique identifier of the parameter. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Action | Integer | Transaction type. Passed using theEnPaymentActionenumeration. |
| State | Integer | Transaction status. Passed using theEnPaymentStateenumeration. |
| TimeCreated | DateTime | Transaction creation time. |
| TimeDone | DateTime | Transaction execution time. |
| WalletType | String | Name of the payment provider. |
| WalletName | String | Name of the wallet via which the transaction is performed. |
| Description | String | Payment description. |
| IP | String | IP address from which the transaction is performed. |
| Locale | String | Name of the region from which the transaction is performed. |
| PolingTime | DateTime | Time of the last data request from the payment system. |
| PolingCounter | Integer | Number of data requests from the payment system. |
| Login | Integer | Account number. |
| Manager | Integer | Login of the manager who processed the payment. |
| DealID | Integer | Ticket of the deal used to post the payment to the trading account. |
| MailID | Integer | User's email address. |
| TaskID | Integer | Identifier of the associated task. Currently unused. |
| Invoice | String | Account number. |
| UserCurrency | String | Account deposit currency. |
| UserCurrencyDigits | Integer | Number of decimal places in the account's deposit currency. |
| UserAmount | Float | Transaction amount requested by the client. |
| UserCommission | Float | Commission charged by the broker according to the settings. |
| WalletCurrency | String | Currency selected by the user in the client terminal when initiating the transaction. |
| WalletCurrencyDigits | Integer | Number of decimal places in the currency selected by the user. |
| WalletAmount | Float | Transaction amount on the payment provider's side. |
| WalletCommission | Float | Payment provider's commission for the transaction. |
| ConversionRate | Float | Exchange rate used to convert the amount from the client's currency into the payment system's currency (or vice versa). |
| ExternalID | Integer | Transaction identifier assigned by the payment system. |
| ExernalErrorCode | Integer | Error code returned by the payment system. |
| ExernalErrorDesc | String | Error description returned by the payment system. |
| PaymentType | Integer | Payment method. Passed using theEnPaymentTypeenumeration. |
| Flags | Integer | Additional wallet flags. Passed using theEnPaymentFlagsenumeration. |
| ClientType | Integer | Client type that initiated the payment. Passed using theEnUsersConnectionTypesenumeration. |
| CustomerFirstName | String | Client's first name. |
| CustomerLastName | String | Client's last name. |
| CustomerBirthDate | DateTime | Client's date of birth. |
| CustomerEmail | String | Client's email. |
| CustomerPhone | String | Client's phone number. |
| CustomerPhoneHome | String | Client's home phone number. |
| CustomerPhoneWork | String | Client's work phone number. |
| CustomerFullName | String | Client's full name. |
| CustomerTIN | String | Client's TIN. |
| CustomerCPF | String | Client's CPF (for Portugal). |
| CustomerDocumentType | String | Client's document type. |
| CustomerDocumentNumber | String | Client's document number. |
| EwalletAccount | String | Account in an electronic payment system. |
| EwalletEmail | String | Mailbox in an electronic payment system. |
| EwalletPhone | String | Phone number in an electronic payment system. |
| EwalletLogin | String | Login in an electronic payment system. |
| BankBranch | String | Bank branch. |
| BankCode | String | Bank code. |
| BankName | String | Bank name. |
| BankAccount | String | Bank account number. |
| BankAccountName | String | Bank account holder's name. |
| BankAccountType | String | Bank account type. |
| BankTaxReasonCode | String | Tax registration reason code. |
| BankAddressLine1 | String | Account holder's address. |
| BankAddressLine2 | String | Account holder's address. |
| BankAddressCity | String | Account holder's city. |
| BankAddressCountry | String | Account holder's country. |
| BankAddressState | String | Account holder's region. |
| BankAddressPostcode | String | Account holder's postal code. |
| BillingAddressLine1 | String | Billing address. |
| BillingAddressLine2 | String | Billing address. |
| BillingAddressCity | String | Billing city. |
| BillingAddressCountry | String | Billing country. |
| BillingAddressState | String | Billing region. |
| BillingAddressPostcode | String | Billing postal code. |
| LivingAddressLine1 | String | Residential address. |
| LivingAddressLine2 | String | Residential address. |
| LivingAddressCity | String | City of residence. |
| LivingAddressCountry | String | Country of Residence. |
| LivingAddressState | String | Region of residence. |
| LivingAddressPostcode | String | Postal code at the place of residence. |
| PaymentDetails | String | Payment description. Used by some systems. |
| PaymentAccountID | Integer | Account identifier. Used by some systems. |
| PaymentPixKey | String | Pix payment system key. |
| MobileOperatorName | String | Mobile operator name. |
| MobileOperatorCode | String | Mobile operator code. |
| CryptoChain | String | Crypto chain. |
| CryptoToken | String | Crypto token. |
| CryptoAddress | String | Crypto address. |
| CryptoDestination | String | Crypto destination tag. |
| CryptoTransaction | String | Crypto transaction. |
| BeneficiaryName | String | Recipient's name. |
| BeneficiaryAddressLine1 | String | Recipient's address. |
| BeneficiaryAddressLine2 | String | Recipient's address. |
| BeneficiaryAddressCity | String | Recipient's city. |
| BeneficiaryAddressCountry | String | Recipient's country. |
| BeneficiaryAddressState | String | Recipient's region. |
| BeneficiaryAddressPostcode | String | Recipient's postal code. |
| BeneficiaryBankBranch | String | Recipient bank branch. |
| BeneficiaryBankCode | String | Recipient bank code. |
| BeneficiaryBankName | String | Recipient bank name. |
| BeneficiaryBankAccount | String | Recipient's bank account number. |
| BeneficiaryBankAccountName | String | Recipient's bank account holder name. |
| BeneficiaryBankAccountType | String | Recipient's bank account type. |
| BeneficiaryBankTaxReasonCode | String | Recipient's tax registration reason code. |
| BeneficiaryBankAddressLine1 | String | Recipient bank address. |
| BeneficiaryBankAddressLine2 | String | Recipient bank address. |
| BeneficiaryBankAddressCity | String | Recipient bank city. |
| BeneficiaryBankAddressCountry | String | Recipient bank country. |
| BeneficiaryBankAddressState | String | Recipient bank region. |
| BeneficiaryBankAddressPostcode | String | Recipient bank postal code. |

---

## mt5_plugin_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_plugin_params

This table stores exported data aboutadditional plugin settings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ParamID | String | The unique identifier of the parameter. |
| Plugin | String | Name of the plugin to which the setting applies. |
| Server | Integer | ID of the trade server for which the plugin is configured. |
| Type | Integer | Parameter type:0 — string1 — integer2 — floating-point number3 — time4 — date5 — date and time6 — list of groups7 — list of symbols8 — bool9 — color |
| Value | String | The value of the parameter. |

---

## mt5_plugins

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_plugins

Data aboutplugin settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Server | Integer | The ID of the trade server, for which the plugin is configured. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Module | String | The name of the plugin module. |
| Enable | Integer | Plugin operation mode: 0 — disabled, 1 — enabled. |
| Flags | Integer | Plugin operation flags:0 — no flags1 — permission to configure the plugin from a manager terminal2 — the profiling mode enabled |

---

## mt5_positions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_positions

Data on positions is exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Position_ID | Integer | Primary key. Internal position identifier used by the backup server to export data. Use the Position field to identify positions in your reports ans databases. The Position field contains the real identifier (ticket) assigned to the position in MetaTrader 5. The Position_ID field is only used for internal purposes and is not related with trading operation tickets. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Login | Integer | The login of the client, to whom the trade position belongs. |
| Symbol | String | The symbol of a trade position. |
| Action | Integer | Position type. Passed in a value of theEnPositionActionenumeration. |
| Digits | Integer | The number of decimal places in the price of a position. |
| DigitsCurrency | Integer | The number of decimal places the deposit currency of the client who has opened the position. |
| Reason | Integer | The reason for position opening. Passed in a value of theEnPositionReasonenumeration. |
| ContractSize | Float | The contract size of the symbol, for which a position is opened. |
| Position | Integer | The ticket (unique identifier) of a trade position in a MetaTrader 5 platform. |
| ExternalID | String | The position ticket (unique number) in an external trading system. |
| TimeCreate | DateTime | Time of position creation, in seconds that have elapsed since 01.01.1970. |
| TimeUpdate | DateTime | Time of the last modification of a position, in seconds that have elapsed since 01.01.1970. The modification time of a position is the time of the last modification of its volume. Virtually, it is the time of the last deal performed by the financial instrument that corresponds to that position. |
| TimeCreateMsc | DateTime | Position generation time in the YYYY-MM-DD HH:MM:SS.MS format. |
| TimeUpdateMsc | DateTime | Time of a trading position last change in the YYYY-MM-DD HH:MM:SS.MS format. The modification time of a position is the time of the last modification of its volume. Virtually, it is the time of the last deal performed by the financial instrument that corresponds to that position. |
| PriceOpen | Float | The weighted average open price of a position. Calculated by the following formula: (price of deal 1 * volume of deal 1 1 + ... + price of deal N * volume of deal N) / (volume of deal 1 + ... + volume of deal N). |
| PriceCurrent | Float | The current price of the symbol, for which a trade position has been opened. |
| PriceSL | Float | The Stop Loss level of a trade position. |
| PriceTP | Float | The Take Profit level of a trade position. |
| Volume | Integer | The volume of a trade position. One unit corresponds to 1/10000 lot. |
| VolumeExt | Integer | The trade position volume with an extended accuracy. One unit corresponds to 1/100000000 lot. |
| Profit | Float | Returns of a trade position in deposit currency. |
| Storage | Float | The swap size for a position in deposit currency. |
| RateProfit | Float | The exchange rate of the profit currency of a position to the deposit currency of a client group. |
| RateMargin | Float | The exchange rate of the margin currency of a position to the client's deposit currency. |
| ExpertID | Integer | The ID of the Expert Advisor that has opened the position. |
| ExpertPositionID | Integer | Position ID. |
| Comment | String | A comment to a position. |
| Dealer | Integer | The login of a dealer, who has processed an order, which opened the position. |
| ActivationMode | Integer | Position activation type. Passed in a value of theEnActivationenumeration. |
| ActivationTime | DateTime | Position activation time in the YYYY-MM-DD HH:MM:SS.MS format. |
| ActivationPrice | Float | Position activation price. |
| ActivationFlags | Integer | Position activation flags. Passed as a value of theEnTradeActivationFlagsenumeration (sum of values of appropriate flags). |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |

---

## mt5_prices

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_prices

Price data of financial instruments is exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Price_ID | Integer | Primary key. Unique symbol ID for more efficient request of the data from the database. Assigned automatically during the export. |
| Symbol | String | Symbol name. |
| Digits | Integer | The number of decimal places in the price. |
| Time | DateTime | The time of quotes coming in the format YYYY-MM-DD HH:MM:SS. |
| BidLast | Float | The Bid price. |
| BidLow | Float | The lowest bid price for the current day . |
| BidHigh | Float | The highest bid price for the current day. |
| BidDir | Integer | The direction of change of the bid price relative to its previous state (0 — unchanged, 1 — upwards, 2 — downwards). |
| AskLast | Float | The Ask price. |
| AskLow | Float | The lowest ask price for the current day. |
| AskHigh | Float | The highest ask price for the current day. |
| AskDir | Integer | The direction of change of the ask price relative to its previous state (0 — unchanged, 1 — upwards, 2 — downwards). |
| LastLast | Float | The price of the last committed transaction. |
| LastLow | Float | The lowest price, at which a deal was executed during the current day. |
| LastHigh | Float | The highest price, at which a deal was executed during the current day. |
| LastDir | Integer | The change direction of the price of the last deal relative to its previous state (0 — unchanged, 1 — upwards, 2 — downwards). |

---

## mt5_report_params

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_report_params

The table stores exported data onadditional report settings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ParamID | String | The unique identifier of the parameter. |
| Report | String | Name of the report to which the setting applies. |
| Server | Integer | ID of the trade server for which the report is configured. |
| Type | Integer | Parameter type:0 — string1 — integer2 — floating-point number3 — time4 — date5 — date and time6 — list of groups7 — list of symbols8 — bool9 — color |
| Value | String | The value of the parameter. |

---

## mt5_reports

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_reports

Data aboutreport settingsis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Server | Integer | The ID of the trade server, for which the report is configured. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Module | String | The name of the report module. |
| Mode | Integer | Report operation mode: 0 — disabled, 1 — enabled. |

---

## mt5_routing

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_routing

Data about trade requestrouting rulesis exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has been changed. |
| Mode | Integer | The state of a routing rule: 0 — disabled, 1 — enabled. |
| Request | Integer | Types of requests for which the rule is applicable. The types are passed using theEnRouteFlagsenumeration (as a sum of flags). |
| Type | Integer | Types of orders for which the rule is applicable. The types are passed using theEnTypeFlagsenumeration (as a sum of flags). |
| Flags | Integer | Currently not used. |
| ActionType | Integer | The value type for Action. Based on this field, it is possible to determine the field in which the Action value is contained: ActionValueInt, ActionValueUInt, ActionValueFloat or ActionValueString.Possible values:0 — the current parameter does not have values (for example,ACTION_CLEAR_TP)1 — the value is located in the ActionValueString field, and its type is string2 — the value is located in the ActionValueInt field, and its type is int3 — the value is located in the UInt field, and its type is uint4 — the value is located in the ActionValueFloat field, and its type is float |
| Action | Integer | The type of action that is applied to a request in accordance with a rule. Passed as a value of theEnRouteActionenumeration. |
| ActionValueInt | Integer | An int value for the action applied to the rule. For example, for the rule "pass to online dealers", the 0 value means that the additional option "skip this rule if no dealers online" is disabled. |
| ActionValueUInt | Integer | A uint value for the action applied to the rule. |
| ActionValueFloat | Fraction | A float value for the action applied to the rule. |
| ActionValueString | String | A string value for the action applied to the rule. |
| Routing_index | Integer | The index number of the configuration in the list, starting from 0. |

---

## mt5_routing_conds

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_routing_conds

This table stores data aboutadditional conditionsspecified in a routing rule.

| Name | Type | Description |
|------|------|-------------|
| Condition_ID | Integer | A unique identifier of the condition. |
| Condition | Integer | Type of the additional condition for the rule. Passed using theEnRouteConditionenumeration. |
| Rule | Integer | A method for comparing a condition with the specified value. Passed using theEnConditionRuleenumeration. |
| Type | Integer | Type of value of the additional condition for a routing rule. Based on this field, it is possible to determine the field in which the Condition value is contained: ValueInt, ValueUInt, ValueFloat or ValueString.Possible values:0 — current parameter does not have values (currently not used)1 — value is located in the ValueString field, and its type is string2 — value is located in the ValueInt field, and its type is int3 — value is located in the ValueUInt field, and its type is uint4 — value is located in the ValueFloat field, and its type is float |
| ValueInt | Integer | An int value for the condition. |
| ValueUInt | Integer | An uint value for the condition. |
| ValueUInt | Integer | An uint value for the condition. Used for volume with extended accuracy. |
| ValueFloat | Float | A float value for the condition. |
| ValueString | String | A string value for the condition. For example, for the "Symbols" condition, the names of symbol (symbol groups) will be specified in this field. |

---

## mt5_routing_dealers

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_routing_dealers

Data aboutdealers/gatewaysto whom trade requests are forwarded for processing in accordance with a routing rule, is exported to this table.

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | The login of a dealer/gateway ID. |
| RoutingName | String | The name of the routing rule in which the dealer/gateway is specified. |

---

## mt5_spread_legs

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_spread_legs

Spread legsare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Leg_ID | Integer | Primary key. A unique record identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Spread_ID | Integer | Identifier of theconfiguration, to which the spread leg belongs. |
| Side | Integer | Spread leg. 0 — leg A, 1 — leg B. |
| Mode | Integer | Symbol indication mode for a spread leg. Passed as a value of theEnLegModeenumeration. |
| Flags | Integer | Spread leg flags. Currently not used. |
| Symbol | String | Symbol or basic asset for a spread leg. |
| TimeFrom | Integer | The beginning of a period for filtering symbols by expiration time when specifying a basic asset for a spread leg. |
| TimeTo | Integer | The end of the period for filtering symbols by expiration time when specifying a basic asset for a spread leg. |
| Ratio | Float | The weight of the specified symbol. |

---

## mt5_spreads

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_spreads

Spreadsettings are exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ID | Integer | Primary key. A unique configuration identifier required for more efficient retrieval of its information from the database. The key is assigned automatically upon export. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the record's Timestamp value has changed, it means the record has been modified. |
| Flags | Integer | Spread configuration flags. Currently not used. |
| MarginInitial | Float | The parameter value used to configure the initial margin. |
| MarginMaintenance | Float | The parameter value used to configure the maintenance margin. |
| MarginType | Integer | Margin charging type. Passed as a value of theEnSpreadMarginTypeenumeration. |

---

## mt5_streamings

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_streamings

The table stores exported data onstreaming serviceintegration settings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ID | Integer | Primary key. A unique identifier of the configuration. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Type | Integer | Type of streaming service. Passed using theEnStreamingTypeenumeration. |
| Flags | Integer | Additional steaming settings. Passed using theEnFlagsenumeration. |
| Address | String | Comma-separated list of streaming service servers. |
| Login | String | Username for connecting to the Kafka cluster. |
| Prefix | String | Prefix added to thefull topic name. |
| ProtocolType | Integer | Security protocol and authentication type used to connect to the streaming service. Passed using theEnProtocolTypeenumeration. |
| CompressionType | Integer | Data compression type. Passed using theEnCompressionTypeenumeration. |

---

## mt5_streaming_groups

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_streaming_groups

The table stores exported data on group settings in thestreaming service. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Group_ID | Integer | Primary key. A unique identifier of the setting. |
| Sreaming_ID | Integer | Identifier of the configuration associated with this setting. |
| Group | String | Full path to the group for which data will be streamed. |

---

## mt5_streaming_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_streaming_symbols

The table stores exported data on symbol settings in thestreaming service. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbols_ID | Integer | Primary key. A unique identifier of the setting. |
| Sreaming_ID | Integer | Identifier of the configuration associated with this setting. |
| Symbol | Integer | Path to the symbol (group of symbols) for which data will be streamed. |

---

## mt5_streaming_topics

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_streaming_topics_enum

This table stores exported settings for data transmitted through thestreaming service. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Topic_ID | Integer | Primary key. A unique topic identifier. |
| Sreaming_ID | Integer | Identifier of the configuration associated with this setting. |
| Topic | String | Topic name. |
| Description | String | Topic description. |
| Flags | Integer | Additional topic settings. Passed using theEnFlagsenumeration. |

---

## mt5_streaming_topic_data

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_streaming_topic_data

This table stores exported additional settings for data transmitted through thestreaming service. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Data_ID | Integer | Primary key. A unique identifier of the setting. |
| Topic_ID | Integer | Identifier of the topic associated with this setting. |
| Type | Integer | Type of transmitted data. Passed using theEnDataTypesenumeration. |

---

## mt5_subscriptions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_subscriptions

The table stores exported data onsubscriptionsettings. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| ID | Integer | Primary key. A unique identifier of the configuration. |
| Timestamp | Integer | A unique values within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp value of a record has changed, the record has been modified. |
| Type | Integer | Configuration type. The type is passed using theEnTypeenumeration. |
| URL | String | Link to an additional subscription description. |

---

## mt5_subscription_countries

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_subscription_countries

The table stores exported data on country settings insubscriptions. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Country_ID | Integer | Primary key. A unique identifier of the setting. |
| Subscription_ID | Integer | Identifier of the configuration associated with this setting. |
| Country | String | Two-letter country code for which the subscription is available. |

---

## mt5_subscription_groups

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_subscription_groups

The table stores exported data on group settings insubscriptions. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Group_ID | Integer | Primary key. A unique identifier of the setting. |
| Subscription_ID | Integer | Identifier of the configuration associated with this setting. |
| Group | String | Full path to the group. |

---

## mt5_subscription_news

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_subscription_news

The table stores exported data on news settings insubscriptions. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| News_ID | Integer | Primary key. A unique identifier of the setting. |
| Subscription_ID | Integer | Identifier of the configuration associated with this setting. |
| Category | String | News categories available by subscription. |
| Language | Integer | News language available by subscription. |

---

## mt5_subscription_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_subscription_symbols

The table stores exported data on news settings insubscriptions. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbols_ID | Integer | Primary key. A unique identifier of the setting. |
| Subscription_ID | Integer | Identifier of the configuration associated with this setting. |
| Level | Integer | Type of price data available by subscription. Price data type is passed by theEnLevelenumeration. |
| Symbols | Integer | Path to the symbol (group of symbols) for which the data is provided by subscription. |
| TickHistory | Integer | Tick data depth available by subscription. Data depth is passed by theEnTickHistoryenumeration. |

---

## mt5_symbols

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_symbols

Symbols'configurations are exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Symbol_ID | Integer | Primary key. Unique symbol ID for more efficient request of the symbol data from the database. Assigned automatically during the export. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Symbol | String | Symbol name. |
| Path | String | Path to a symbol. |
| ISIN | String | International Securities Identification Number (ISIN) of a symbol. |
| Description | String | Symbol description. |
| International | String | The international symbol name. |
| Category | String | The name of the category or sector to which the symbol belongs. |
| Exchange | String | The name of the exchange in which the security is traded. |
| CFI | String | Instrument classification in accordance with the ISO 10962 standard. |
| Sector | Integer | The economic sector the instrument belongs to. Passed as a value of theEnSectorsenumeration. |
| Industry | Integer | The industry branch the instrument belongs to. Passed as a value of theEnIndustriesenumeration. |
| Country | String | The country of the company whose shares are traded on the stock exchange. |
| Basis | String | The underlying asset of a derivative financial instrument. |
| Source | String | The name of the source symbol whose quotes are used for the current financial instrument. |
| Page | String | The address of the web page of a symbol. |
| CurrencyBase | String | The base currency of a symbol. |
| CurrencyBaseDigits | Integer | The accuracy of conversion into the base currency. |
| CurrencyProfit | String | The profit currency for a symbol. |
| CurrencyProfitDigits | Integer | The accuracy of conversion into the profit currency. |
| CurrencyMargin | String | The symbol margin currency. |
| CurrencyMarginDigits | Integer | The accuracy of conversion into the margin currency. |
| Color | COLORREF | The color of the symbol in the "Market Watch" window of the terminals. |
| ColorBackground | COLORREF | The color of the symbol background in the "Market Watch" window of the terminals. |
| Digits | Integer | The number of decimal places in the price of the symbol. |
| Point | Float | Point size. Calculated as 1/10^Digits. |
| Multiply | Float | The value to multiply the price to, to get the number of points. Calculated as 10^Digits. |
| TickFlags | Integer | Options for working with tick data. Passed as a value of theEnTicksFlagsenumeration (sum of values of appropriate flags). |
| TickBookDepth | Integer | The range of the Depth of Market. |
| FilterSoft | Integer | The soft level of price filtering. |
| FilterSoftTicks | Integer | The value of the ticks counter for the soft filtering. |
| FilterHard | Integer | The hard level of price filtering. |
| FilterHardTicks | Integer | The value of the ticks counter for the hard filtering. |
| FilterDiscard | Integer | The discard level of price filtering. |
| FilterSpreadMax | Integer | The maximum allowed spread value. |
| FilterSpreadMin | Integer | The minimum allowed spread. |
| SubscriptionsDelay | Integer | The delivery delay for the quotes provided by subscription. Indicated in minutes. |
| TradeMode | Integer | The symbol trading mode. Passed in a value of theEnTradeModeenumeration. |
| CalcMode | Integer | The mode of margin and profit calculation. Passed in a value of theEnCalcModeenumeration. |
| ExecMode | Integer | Execution mode of a symbol. Passed in a value of theEnExecutionModeenumeration. |
| GTCMode | Integer | Types of orders that can be set for the symbol. Passed as a value of theEnGTCModeenumeration (sum of values of appropriate flags). |
| FillFlags | Integer | Types of filling allowed for the symbol. Passed as a value of theEnFillingFlagsenumeration (sum of values of appropriate flags). |
| ExpirFlags | Integer | Available types of order expiration for a symbol. Passed as a value of theEnExpirationFlagsenumeration (sum of values of appropriate flags). |
| Spread | Integer | Symbol spread size. |
| SpreadBalance | Integer | Symbol spread balance.Spread balance is set a shift from the equal distribution of the spread value between Bid and Ask prices. For example, if the spread is equal to 10 and it is distributed as -5 Bid/+5 Ask, then the spread balance value is 0. The -6 Bid/+4 Ask ratio corresponds to value -1, ratio -4 Bid/+6 Ask corresponds to value 1. |
| SpreadDiff | Integer | Symbol spread difference.This parameter returns the base value of the spread, which is actually equal to 0. To work with spread difference of a particular group, thecorresponding parameter of the groupshould be used. |
| SpreadDiffBalance | Integer | Spread balance difference.This parameter returns the base value of the balance of spread difference, which is actually equal to 0. To work with the balance of spread difference of a certain group, thecorresponding parameter of the groupshould be used. |
| TickValue | Float | The price of one tick of a symbol. |
| TickSize | Float | The size of one tick of a symbol. |
| ContractSize | Float | The contract size for the symbol. |
| StopsLevel | Integer | The price band, within which placing stop orders is not allowed. |
| FreezeLevel | Integer | The price band, within which it is not allowed to modify orders and positions. |
| QuotesTimeout | Integer | The time to wait for quotes in seconds, after which trading is automatically disabled for the symbol. |
| VolumeMin | Integer | The minimum volume of trade operations for a symbol. One unit corresponds to 1/10000 lot. |
| VolumeMinExt | Integer | The minimum volume of trade operations for the symbol for the group with extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeMax | Integer | The maximum volume of trade operations for a symbol. One unit corresponds to 1/10000 lot. |
| VolumeMaxExt | Integer | The maximum volume of trade operations for the symbol for the group with extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeStep | Integer | The volume change step for trade operations for a symbol. One unit corresponds to 1/10000 lot. |
| VolumeStepExt | Integer | The volume change step allowed for trade operations for the symbol, with extended accuracy. One unit corresponds to 1/100000000 lot. |
| VolumeLimit | Integer | The maximum allowed aggregate volume of positions and orders for a symbol in one direction. One unit corresponds to 1/10000 lot. |
| VolumeLimitExt | Integer | The maximum aggregate volume (with extended accuracy) of positions and orders for the symbol in one direction. One unit corresponds to 1/100000000 lot. |
| MarginFlags | Integer | Additional margin checking modes. Passed in a value of theEnMarginFlagsenumeration. |
| MarginInitial | Float | The size of the initial margin. |
| MarginMaintenance | Float | The size of the maintenance margin. |
| MarginInitialBuy | Float | The initial margin rate for market Buy orders. |
| MarginInitialSell | Float | The initial margin rate for market Sell orders. |
| MarginInitialBuyLimit | Float | The initial margin rate for Buy Limit orders. |
| MarginInitialSellLimit | Float | The initial margin rate for Sell Limit orders. |
| MarginInitialBuyStop | Float | The initial margin rate for Buy Stop orders. |
| MarginInitialSellStop | Float | The initial margin rate for Sell Stop orders. |
| MarginInitialBuyStopLimit | Float | The initial margin rate for Buy Stop Limit orders. |
| MarginInitialSellStopLimit | Float | The initial margin rate for Sell Stop Limit orders. |
| MarginMaintenanceBuy | Float | The maintenance margin rate for market Buy orders. |
| MarginMaintenanceSell | Float | The maintenance margin rate for market Sell orders. |
| MarginMaintenanceBuyLimit | Float | The maintenance margin rate for Buy Limit orders. |
| MarginMaintenanceSellLimit | Float | The maintenance margin rate for Sell Limit orders. |
| MarginMaintenanceBuyStop | Float | The maintenance margin rate for Buy Stop orders. |
| MarginMaintenanceSellStop | Float | The maintenance margin rate for Sell Stop orders. |
| MarginMaintenanceBuyStopLimit | Float | The maintenance margin rate for Buy Stop Limit orders. |
| MarginMaintenanceSellStopLimit | Float | The maintenance margin rate for Sell Stop Limit orders. |
| MarginHedged | Float | The hedged margin value. |
| SwapMode | Integer | The swap calculation mode for a symbol. Passed in a value of theEnSwapModeenumeration. |
| SwapLong | Float | The swap size for long positions. |
| SwapShort | Float | The swap size for short positions. |
| SwapYearDay | Integer | The number of days in a year used in calculating swap percent. Passed by theEnSwapDaysenumeration value. |
| SwapFlags | Integer | Additional swap settings. Passed by theEnSwapFlagsenumeration value. |
| SwapRateSunday | Float | Swap multiplier for Sundays. |
| SwapRateMonday | Float | Swap multiplier for Mondays. |
| SwapRateTuesday | Float | Swap multiplier for Tuesdays. |
| SwapRateWednesday | Float | Swap multiplier for Wednesdays. |
| SwapRateThursday | Float | Swap multiplier for Thursdays. |
| SwapRateFriday | Float | Swap multiplier for Fridays. |
| SwapRateSaturday | Float | Swap multiplier for Saturdays. |
| TimeStart | Integer | The start date of trading for a symbol. It is considered that there is no time limitation for trading by a symbol if both TimeStart and TimeExpiration are equal to 0. |
| TimeExpiration | Integer | The date of trading expiration for a symbol. It is considered that there is no time limitation for trading by a symbol if both TimeStart and TimeExpiration are equal to 0. |
| REFlags | Integer | The request execution flags. Passed as a value of theEnRequestsFlagsenumeration (sum of values of appropriate flags). |
| RETimeout | Integer | Time in seconds during which the price issued by a dealer in the request execution mode is valid. |
| IECheckMode | Integer | Check mode for instant execution. Passed in a value of theEnInstantModeenumeration. |
| IETimeout | Integer | The maximum allowed difference between the time of arrival of the price, at which the client places an order, and the time of the last price. |
| IESlipProfit | Integer | The maximum allowed slippage in the profitable direction during instant execution. |
| IESlipLosing | Integer | The maximum allowed slippage in the loss direction during instant execution. |
| IEVolumeMax | Integer | The maximum volume of a trade operation that can be executed in the instant execution mode. One unit corresponds to 1/10000 lot. |
| IEVolumeMaxExt | Integer | The maximum volume (with extended accuracy) of a trade operation that can be executed in the instant execution mode. One unit corresponds to 1/100000000 lot. |
| PriceSettle | Float | The clearing price of the previous session. |
| PriceLimitMax | Float | The maximum allowed price of the symbol. |
| PriceLimitMin | Float | The minimum allowed price of the symbol. |
| TradeFlags | Integer | The trade flags of the symbol. Passed in a value of theEnTradeFlagsenumeration. |
| OrderFlags | Integer | The flags of order types that are allowed for the symbol. Passed in a value of theEnOrderFlagsenumeration (sum of values of appropriate flags). |
| MarginRateLiquidity | Float | The liquidity rate of the symbol. It determines the amount of the current value of an asset for the specified financial instrument, which will be taken into account as collateral (accounted for in client's equity). |
| MarginRateCurrency | Float | The margin currency rate (rate change radius of the currency, a futures contract is denominated in, relative to the Russian ruble). |
| FaceValue | Float | The face value of a bond. |
| AccruedInterest | Float | The accrued interest of a bond. |
| SpliceType | Integer | The futures contract splicing type. |
| SpliceTimeType | Integer | The date of splicing of the futures contracts. |
| SpliceTimeDays | Integer | The offset of splicing of the futures contracts. |
| OptionMode | Integer | Optiontype and style:0 means a European call option1 means a European put option2 means an American call option3 means an American put option |
| PriceStrike | Float | The price, at which an option gives the right to buy or sell an asset (the strike price). |
| FilterGap | Integer | The difference between the previous and the next quote, starting from which agapis considered to be formed. |
| FilterGapTicks | Integer | The number of ticks for disabling thegap mode. If no new gap occurs within the specified number of quotes, the mode is disabled. |
| TickChartMode | Integer | The mode of creation of the symbol chart: 0 — using the Bid price, 1 — using the Last price. |

---

## mt5_symbols_sessions

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_symbols_sessions

Data on symbols' trade and quoting sessions is exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Session_ID | Integer | Primary key. Unique session ID. Assigned automatically during the export. |
| Symbol_ID | Integer | UniqueID of the symbol, to which the session is applied. |
| Type | Integer | Session type: 0 - quoting, 1 - trade. |
| Day | Integer | Day of the week from 0 to 6. 0 - Sunday, 6 - Saturday. |
| Open | Integer | The opening time of a trading or quoting session of a symbol in minutes elapsed since 00:00. For example, 100 denotes 01:40. |
| Close | Integer | The closing time of a trading or quoting session of a symbol in minutes elapsed since 00:00. |

---

## mt5_time

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_time

Platformtrading time settingsare exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| TimeZone | Integer | The time zone of a server in minutes from GMT. For example: 0 = GMT, -60 = GMT - 1, 60 = GMT + 1. |
| Timestamp | Integer | A unique value within the table. Used by MetaTrader 5 servers for internal purposes. If the Timestamp of a record has changed, it means that the record has changed. |
| TimeServer | String | The address of the current time synchronization server. |
| Daylight | Integer | Daylight Saving Time mode: 0 — off, 1 — on. |
| DaylightState | Integer | The presence of the daylight saving time in the platform time zone. 0 means no daylight saving time is applied in the platform time zone. Otherwise, any non-zero value is used. |

---

## mt5_time_weekdays

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_time_weekdays

Platform'sworking time scheduleby days is exported to this table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| TimeZone | Integer | The time zone of a server in minutes from GMT. For example: 0 = GMT, -60 = GMT - 1, 60 = GMT + 1. Corresponds to the TimeZone value in themt5_timetable. |
| Day | Integer | The ordinal number of the day of the week. For example, 0 is Sunday, 6 is Saturday. |
| 00 | Integer | Flag of working time in the period from 00:00 to 00:59. 0 — non-working time, 1 — working time. |
| 01 | Integer | Flag of working time in the period from 01:00 to 01:59. 0 — non-working time, 1 — working time. |
| ... | Integer | Further similar fields apply for each hour of the day. |
| 23 | Integer | Flag of working time in the period from 23:00 to 23:59. 0 — non-working time, 1 — working time. |

---

## mt5_users

**URL:** https://support.metaquotes.net/en/docs/mt5/platform/components/backup_server/sql_export/sql_mt5_users

Data onaccountdatabase is exported to the table. The table contains the following fields:

| Name | Type | Description |
|------|------|-------------|
| Login | Integer | Primary key. The login of a user. |
| Timestamp | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| TimestampTrade | Integer | Unique record within the table. It is used for internal purposes of MetaTrader 5 servers. If the timestamp is changed for a record, it means that the record has been changed. |
| Group | String | User group. |
| CertSerialNumber | Integer | The number of a last used certificate for user authorization. |
| Rights | Integer | Flags of the users permissions. Passed using a value of theEnUserRightsenumeration (sum of values of appropriate flags). |
| Registration | DateTime | Time of a client record generation in the YYYY-MM-DD HH:MM:SS format. |
| LastAccess | DateTime | The date of the last connection using an account in the YYYY-MM-DD HH:MM:SS format. This field is not updated in real time, in order to save traffic and reduce the load on the platform. The value is only updated when the user connects to the platform, if more than 24 hours have passed since the previous connection. |
| LastPassChange | DateTime | The date of the last password change. |
| LastIP | String | The IP address from which the user last connected to the server. |
| FirstName | String | The first name of the client. |
| LastName | String | The last name of the client. |
| MiddleName | String | The middle name of the client. |
| Company | String | The name of user's company. |
| Account | String | The number of a user's account in an external bank. |
| Country | String | The user's country of residence. |
| Language | Integer | User's language in the format LANGID used inMS Windows(value from Prim.lang.identifier). |
| ClientID | Integer | The identifier of theclient, to whom the trading account corresponds. |
| City | String | The user's city of residence. |
| State | String | The user's state (region) of residence. |
| ZIPCode | String | The user's zip code. |
| Address | String | The address of the user. |
| Phone | String | The user's phone number. |
| EMail | String | The email address of the user. |
| ID | String | The number of a user's identity document. |
| Status | String | Client's status. |
| Comment | String | A comment to the user. |
| Color | COLORREF | The color of the user. This is the color of the user's requests shown when handling the requests via the manager terminal. |
| PhonePassword | String | The user's phone password. |
| Leverage | Integer | The size of a user's leverage. |
| Agent | Integer | Agent account number of the user. |
| Balance | Float | The current balance of a user. |
| Credit | Float | The current amount of funds credited to the user. |
| InterestRate | Float | The amount accrued for the current month calculated based on the annual interest rate. |
| CommissionDaily | Float | The amount of commissions charged from the user for a day. |
| CommissionMonthly | Float | The total amount of commissions charged from the user for the current month. |
| BalancePrevDay | Float | The value of the user's balance as of the end of the previous day. |
| BalancePrevMonth | Float | The value of a user's balance as of the end of the previous trading month. |
| EquityPrevDay | Float | The user's equity as of the end of the previous day. |
| EquityPrevMonth | Float | The value of the user's equity as of the end of the previous trading month. |
| TradeAccounts | String | Account numbers in external trading systems and gateway identifiers used for working with that systems. The string format is: gateway_ID=account_number\|gateway_ID=account_number... |
| MQID | String | MetaQuotes ID of the user. |
| LeadCampaign | String | Name of themarketing campaigna client was attracted by. |
| LeadSource | String | Lead source(address of the website a client has come from). |
| ApiData | String | User data which can be added via MetaTrader 5 API. Sample user data entry:  [{pos:0,app_id:1,valInt:500,valUInt:500,valDbl:0.00000000}]. It specifies the user data index, the ID of the application that added it, as well as the data of three types: Int, UInt and double. The string may contain up to 16 such entries. |
| LimitOrders | Integer | The maximum number of active (placed) pending orders allowed on the account. |
| LimitPositions | Integer | Maximum value of open positions allowed on the account. |

---

