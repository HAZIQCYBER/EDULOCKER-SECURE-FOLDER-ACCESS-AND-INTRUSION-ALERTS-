# gui_components.py
import tkinter as tk
from tkinter import messagebox, simpledialog

def popup_info(title, message):
    messagebox.showinfo(title, message)

def popup_error(title, message):
    messagebox.showerror(title, message)

def ask_input(prompt):
    return simpledialog.askstring("Input", prompt)
