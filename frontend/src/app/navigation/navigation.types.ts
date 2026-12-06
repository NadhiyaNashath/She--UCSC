import type { NavigatorScreenParams } from '@react-navigation/native';

// Routes carry no report content or location. Sensitive data stays in memory, never in params.
export type ReportStackParamList = {
  ReportDescribe: undefined;
  ReportWho: undefined;
  ReportWhen: undefined;
  ReportConsent: undefined;
  ReportDetails: undefined;
  ReportReview: undefined;
  ReportSubmitted: { demo?: boolean } | undefined;
  ReportGuidance: { reportId: string };
  ReportLocationPicker: {
    onSelect: (coord: { latitude: number; longitude: number }) => void;
    // Where the pin starts, e.g. the location suggested from the description.
    initial?: { latitude: number; longitude: number };
  };
};

export type MainTabParamList = {
  Home: undefined;
  Report: NavigatorScreenParams<ReportStackParamList> | undefined;
  SafetyMap: undefined;
  Account: undefined;
};

export type RootStackParamList = {
  Auth: undefined;
  MainTabs: NavigatorScreenParams<MainTabParamList> | undefined;
  Sos: undefined;
  ReportHistory: undefined;
  // Only the report ID: the questions and answers stay in the screen's memory.
  ReportFollowups: { reportId: string };
};
