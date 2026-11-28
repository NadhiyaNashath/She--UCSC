import type { PropsWithChildren, ReactNode, Ref } from 'react';
import {
  ScrollView, StyleSheet, View, type NativeScrollEvent, type NativeSyntheticEvent, type ScrollViewInstance,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { tokens } from '../theme/tokens';

type ScreenContainerProps = PropsWithChildren<{
  /** Stays at the top of the screen while the content scrolls beneath it. */
  floating?: ReactNode;
  onScroll?: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
  scrollRef?: Ref<ScrollViewInstance>;
  /** Fixed below the scrolling content, which ends above it. */
  docked?: ReactNode;
  /** Set under a navigator header, which already clears the status bar. */
  belowHeader?: boolean;
}>;

export function ScreenContainer({
  children, floating, onScroll, scrollRef, belowHeader, docked,
}: ScreenContainerProps) {
  return (
    <SafeAreaView style={styles.safeArea} edges={belowHeader ? ['left', 'right'] : ['top', 'left', 'right']}>
      <View style={styles.body}>
        <ScrollView ref={scrollRef} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"
          onScroll={onScroll} scrollEventThrottle={onScroll ? 64 : undefined} testID="screen-scroll">
          {children}
        </ScrollView>
        {floating ? <View style={styles.floating} pointerEvents="box-none">{floating}</View> : null}
      </View>
      {docked}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: tokens.colors.screenBackground },
  body: { flex: 1 },
  content: { flexGrow: 1, padding: tokens.spacing.lg, gap: tokens.spacing.lg },
  floating: { position: 'absolute', top: tokens.spacing.sm, left: tokens.spacing.md, right: tokens.spacing.md },
});
