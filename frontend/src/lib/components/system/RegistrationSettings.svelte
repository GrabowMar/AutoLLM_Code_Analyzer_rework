<script lang="ts">
	/**
	 * RegistrationSettings — the System page's "Registration" tab: whether new
	 * accounts can sign up, and which email addresses or domains may. Staff only
	 * (the page gates it); enforced server-side by backend.system.services.registration.
	 */
	import { onMount } from 'svelte';
	import * as Card from '$lib/components/ui/card';
	import { Button } from '$lib/components/ui/button';
	import { Switch } from '$lib/components/ui/switch';
	import { Textarea } from '$lib/components/ui/textarea';
	import ErrorAlert from '$lib/components/ErrorAlert.svelte';
	import LoadingState from '$lib/components/LoadingState.svelte';
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import { formatApiError } from '$lib/api/core';
	import {
		getRegistrationSettings,
		updateRegistrationSettings,
		type RegistrationSettings,
	} from '$lib/api/client';

	let current = $state<RegistrationSettings | null>(null);
	let open = $state(false);
	let emailsText = $state('');
	let loadError = $state<string | null>(null);
	let saving = $state(false);
	let saveMsg = $state<{ ok: boolean; text: string } | null>(null);

	const savedText = $derived(current ? current.allowed_emails.join('\n') : '');
	const normalized = (text: string) =>
		text
			.split(/[\s,;]+/)
			.map((e) => e.trim().toLowerCase())
			.filter(Boolean)
			.join('\n');
	const dirty = $derived(
		!!current && (open !== current.registration_open || normalized(emailsText) !== savedText),
	);
	const entryCount = $derived(normalized(emailsText).split('\n').filter(Boolean).length);

	function reset(next: RegistrationSettings) {
		current = next;
		open = next.registration_open;
		emailsText = next.allowed_emails.join('\n');
	}

	onMount(async () => {
		try {
			reset(await getRegistrationSettings());
		} catch (e) {
			loadError = formatApiError(e);
		}
	});

	async function save(changes: { registration_open?: boolean | null; allowed_emails?: string }) {
		saving = true;
		saveMsg = null;
		try {
			reset(await updateRegistrationSettings(changes));
			saveMsg = { ok: true, text: 'Saved. Applies to the next sign-up.' };
		} catch (e) {
			saveMsg = { ok: false, text: formatApiError(e) };
		} finally {
			saving = false;
		}
	}

	function summary(s: RegistrationSettings): string {
		if (!s.registration_open) return 'Closed: only people with an administrator invite link can register.';
		if (s.allowed_emails.length === 0) return 'Open to anyone.';
		return `Open to ${s.allowed_emails.length} listed address${s.allowed_emails.length === 1 ? '' : 'es or domains'}; administrator invite links still work for anyone.`;
	}
</script>

{#if loadError}
	<ErrorAlert message={loadError} />
{:else if !current}
	<LoadingState label="loading registration settings" />
{:else}
	<Card.Root class="gap-0 py-0">
		<Card.Header class="border-b border-border py-3">
			<Card.Title>Who can create an account</Card.Title>
			<Card.Description>{summary(current)}</Card.Description>
		</Card.Header>
		<Card.Content class="divide-y divide-border p-0">
			<div class="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
				<div class="min-w-0">
					<p class="text-sm font-medium">Registration open</p>
					<p class="text-xs text-muted-foreground">
						{#if current.registration_open_setting === null}
							Following the server default (DJANGO_ACCOUNT_ALLOW_REGISTRATION = {current.environment_default ? 'on' : 'off'}) until you save a choice.
						{:else}
							Set here{current.updated_by ? ` by ${current.updated_by}` : ''}; the server default ({current.environment_default ? 'on' : 'off'}) is ignored.
							<button type="button" class="underline underline-offset-2 hover:text-foreground disabled:opacity-50" disabled={saving} onclick={() => save({ registration_open: null })}>Use server default</button>
						{/if}
					</p>
				</div>
				<Switch bind:checked={open} label="Registration open" />
			</div>
			<div class="space-y-2 px-4 py-3">
				<div>
					<label for="allowed-emails" class="text-sm font-medium">Allowed emails</label>
					<p id="allowed-emails-help" class="text-xs text-muted-foreground">
						One per line: a full address (<code>ana@uni.edu</code>) or a whole domain (<code>@uni.edu</code>, that domain only, not its subdomains). Leave empty to allow any address. Also applies when someone adds an email to their account; existing accounts are not affected.
					</p>
				</div>
				<Textarea
					id="allowed-emails"
					aria-describedby="allowed-emails-help"
					rows={6}
					placeholder={'@uni.edu\nana@example.com'}
					class="font-mono text-sm"
					disabled={!open}
					bind:value={emailsText}
				/>
				<p class="text-xs text-muted-foreground">
					{#if !open}Only used while registration is open.{:else}{entryCount === 0 ? 'Any address may register.' : `${entryCount} entr${entryCount === 1 ? 'y' : 'ies'}.`}{/if}
				</p>
			</div>
		</Card.Content>
		<div class="flex flex-wrap items-center justify-end gap-3 border-t border-border px-4 py-2.5">
			{#if saveMsg}
				<p class="mr-auto text-xs {saveMsg.ok ? 'text-muted-foreground' : 'text-danger-fg'}" role="status">{saveMsg.text}</p>
			{/if}
			<Button variant="outline" size="sm" disabled={!dirty || saving} onclick={() => current && reset(current)}>Reset</Button>
			<Button size="sm" disabled={!dirty || saving} onclick={() =>
					save({
						// Only pin the switch when it changed, so "follow the server default" survives a list edit.
						...(open !== current?.registration_open ? { registration_open: open } : {}),
						allowed_emails: emailsText,
					})}>
				{#if saving}<LoaderCircle class="size-3.5 animate-spin" />{/if}
				Save
			</Button>
		</div>
	</Card.Root>
{/if}
